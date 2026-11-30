import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from pandana import Network
import pandana


@pytest.fixture(scope="module")
def network():
    ids = [2**40 + i for i in range(4)]
    x = pd.Series([0., 1., 10., 11.], index=ids)
    y = pd.Series([0.] * 4, index=ids)
    return Network(x, y, pd.Series([ids[0], ids[2]]),
                   pd.Series([ids[1], ids[3]]),
                   pd.DataFrame({"length": [1., 2.], "time": [3., 4.]}),
                   twoway=False)


@pytest.mark.parametrize("size", [0, 1, 2, 7, 31, 1024, 10000])
@pytest.mark.parametrize("impno", [0, 1])
def test_raw_matches_vector_and_keeps_inputs(network, size, impno):
    rng = np.random.default_rng(size)
    sources = rng.integers(0, 4, size=size, dtype=np.int32)
    targets = rng.integers(0, 4, size=size, dtype=np.int32)
    sources_before, targets_before = sources.copy(), targets.copy()
    sources.flags.writeable = False
    targets.flags.writeable = False
    expected = network.net.shortest_path_distances(sources, targets, impno)
    actual = network.net.shortest_path_distances_raw(sources, targets, impno)
    assert actual.dtype == np.float64
    assert actual.flags.owndata
    assert np.array_equal(actual, expected)
    assert np.array_equal(sources, sources_before)
    assert np.array_equal(targets, targets_before)
    repeated = network.net.shortest_path_distances_raw(sources, targets, impno)
    assert np.array_equal(actual, repeated)
    assert not np.shares_memory(actual, repeated)


@pytest.mark.parametrize("bad", [-1, 4, np.iinfo(np.int32).max])
@pytest.mark.parametrize("side", [0, 1])
def test_raw_rejects_invalid_indices(network, bad, side):
    args = [np.array([0], dtype=np.int32), np.array([1], dtype=np.int32)]
    args[side][0] = bad
    with pytest.raises(ValueError, match="out of range"):
        network.net.shortest_path_distances_raw(*args)


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("kind", ["none", "dtype", "stride", "rank", "alignment", "length"])
def test_raw_rejects_invalid_buffers(network, side, kind):
    args = [np.array([0, 0], dtype=np.int32), np.array([1, 1], dtype=np.int32)]
    if kind == "none":
        args[side] = None
    elif kind == "dtype":
        args[side] = args[side].astype(np.int64)
    elif kind == "stride":
        args[side] = np.zeros(4, dtype=np.int32)[::2]
    elif kind == "rank":
        args[side] = args[side].reshape(1, 2)
    elif kind == "alignment":
        args[side] = np.ndarray(2, dtype=np.int32, buffer=bytearray(9), offset=1)
    else:
        args[side] = args[side][:1]
    with pytest.raises((ValueError, TypeError)):
        network.net.shortest_path_distances_raw(*args)


@pytest.mark.parametrize("impno", [-1, 2])
def test_raw_rejects_invalid_impedance(network, impno):
    ids = np.array([], dtype=np.int32)
    with pytest.raises(ValueError, match="impedance"):
        network.net.shortest_path_distances_raw(ids, ids, impno)


def test_public_large_external_ids_directed_and_multiple_weights(network):
    ids = list(network.node_ids)
    with pytest.warns(UserWarning, match="for 1 node pair not connected"):
        lengths = network.shortest_path_lengths(
            [ids[0], ids[1], ids[2]], [ids[1], ids[0], ids[3]], "length")
    assert isinstance(lengths, list)
    assert lengths == [1., 4294967.295, 2.]
    assert network.shortest_path_lengths([ids[0]], [ids[1]], "time") == [3.]
    assert network.shortest_path_lengths([], [], "length") == []


def test_constructor_rejects_null_weights_in_subprocess():
    code = """
import sys
import numpy as np
from pandana.cyaccess import cyaccess
if sys.platform == 'win32':
    import ctypes
    ctypes.windll.kernel32.SetErrorMode(3)
try:
    cyaccess(np.arange(2, dtype=np.int32), np.zeros((2, 2)),
             np.array([[0, 1]], dtype=np.int32), None)
except (TypeError, ValueError):
    print('NULL_WEIGHTS_REJECTED')
else:
    raise AssertionError('Null weights accepted')
"""
    env = dict(os.environ, PYTHONPATH=str(Path(pandana.__file__).resolve().parent.parent))
    result = subprocess.run([sys.executable, "-c", code], env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NULL_WEIGHTS_REJECTED" in result.stdout


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("kind", ["masked", "overridden"])
def test_raw_validates_underlying_subclass_values(network, side, kind):
    class MisleadingArray(np.ndarray):
        def min(self, *args, **kwargs):
            return 0

        def max(self, *args, **kwargs):
            return 0

    args = [np.array([0, 0], dtype=np.int32), np.array([1, 1], dtype=np.int32)]
    invalid = np.array([-1, 0], dtype=np.int32)
    args[side] = (np.ma.array(invalid, mask=[True, False]) if kind == "masked"
                  else invalid.view(MisleadingArray))
    with pytest.raises(ValueError, match="out of range"):
        network.net.shortest_path_distances_raw(*args)


def test_raw_known_fractional_multiedge_and_self_distances():
    ids = [2**40 + i for i in range(3)]
    net = Network(pd.Series([0., 1., 2.], index=ids), pd.Series([0.] * 3, index=ids),
                  pd.Series(ids[:2]), pd.Series(ids[1:]),
                  pd.DataFrame({"length": [.125, .25]}), twoway=False)
    sources = np.array([0, 0, 1, 2], dtype=np.int32)
    targets = np.array([0, 2, 2, 0], dtype=np.int32)
    assert np.array_equal(net.net.shortest_path_distances_raw(sources, targets),
                          [0., .375, .25, 4294967.295])


@pytest.mark.parametrize("invalid_side", ["origin", "destination"])
@pytest.mark.parametrize("missing_kind", ["unknown", "nan"])
def test_public_unknown_query_id_raises(network, invalid_side, missing_kind):
    ids = list(network.node_ids)
    missing = max(ids) + 100 if missing_kind == "unknown" else np.nan
    sources, targets = [ids[0]], [ids[-1]]
    if invalid_side == "origin":
        sources[0] = missing
    else:
        targets[0] = missing
    # Missing IDs must not depend on platform-specific NaN-to-integer casts.
    with np.errstate(invalid="raise"):
        with pytest.raises(ValueError, match="out of range"):
            network.shortest_path_lengths(sources, targets, "length")
