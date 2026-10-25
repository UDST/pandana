# test direct use of cyccess (c++/cython extension)

import pandas as pd
import numpy as np
import pytest
import os
from numpy.testing import assert_almost_equal
from pandana.cyaccess import cyaccess
from pandana.loaders.pandash5 import open_hdf_store


def sample_path():
    return os.path.join(os.path.dirname(__file__), 'osm_sample.h5')


@pytest.fixture(scope="module")
def nodes_and_edges():
    with open_hdf_store(
            sample_path(), migrate_legacy=True) as store:
        nodes = store.nodes.copy()
        edges = store.edges[["from", "to"]].copy()
        edge_weights = store.edges[["weight"]].copy()

    return nodes, edges, edge_weights


@pytest.fixture(scope="module")
def net(nodes_and_edges):
    nodes, edges, edge_weights = nodes_and_edges

    # this kinda sucks, but internally node ids are indexes, not
    node_locations = pd.Series(np.arange(len(nodes)), index=nodes.index)
    edges["from"] = node_locations.loc[edges["from"]].values
    edges["to"] = node_locations.loc[edges["to"]].values

    net = cyaccess(
        nodes.index.values.astype('int32'),
        nodes.values,
        edges.values.astype('int32'),
        edge_weights.transpose().values,
        True
    )

    net.precompute_range(10)

    return net


def test_agg_analysis(net, nodes_and_edges):
    nodes = nodes_and_edges[0]
    NUM_NODES = 30
    np.random.seed(0)
    random_node_ids = np.random.choice(np.arange(len(nodes)), NUM_NODES).astype("int32")
    random_vals = np.random.random(NUM_NODES) * 100
    net.initialize_access_var(b'test', random_node_ids, random_vals)
    ret = net.get_all_aggregate_accessibility_variables(10, b'test', b'sum', b'flat')
    ret = pd.Series(ret)
    assert_almost_equal(ret[0], 159.208338, decimal=4)
    assert_almost_equal(ret[50], 94.466888, decimal=4)

    # test missing aggregation type
    ret = net.get_all_aggregate_accessibility_variables(10, b'test', b'this is', b'bogus')
    assert np.all(np.isnan(ret))


def test_poi_analysis(net, nodes_and_edges):
    nodes = nodes_and_edges[0]
    NUM_NODES = 30
    np.random.seed(0)
    random_node_ids = np.random.choice(np.arange(len(nodes)), NUM_NODES).astype("int32")
    net.initialize_category(10, 3, b'0', random_node_ids)
    dists, poi_ids = net.find_all_nearest_pois(10, 3, b'0')
    df = pd.DataFrame(poi_ids)
    assert df.loc[0, 0] == 6
    assert df.loc[0, 1] == 25
    assert df.loc[0, 2] == 20
    s = df[0].value_counts()
    assert s[-1] == 1081
    assert s[5] == 1
    ret = net.find_all_nearest_pois(10, 3, b'0')
    df = pd.DataFrame(dists)
    assert df.loc[0, 0] == 4
    assert df.loc[0, 1] == 6
    assert df.loc[0, 2] == 6
    s = df[0].value_counts()
    assert s[10] == 37
    assert s[5] == 41


def test_shortest_path(net):
    route = pd.Series(net.shortest_path(996, 71))
    # interestingly this route has two shortest poths both of length 24
    assert len(route) == 24
    assert route[12] == 1314
    assert route.iloc[20] == 345
    assert net.shortest_path_distance(996, 71) == 23


def test_fixed_graph_shortest_path_distances(net):
    node_pairs_and_distances = np.array([
        (342, 45, 17),
        (444, 936, 28),
        (1140, 1, 35),
        (317, 1316, 33),
        (1196, 1129, 22),
        (921, 1065, 35),
        (184, 1036, 17),
        (748, 511, 11),
        (820, 1074, 34),
        (1247, 866, 6),
        (938, 346, 28),
        (596, 164, 7),
        (1301, 990, 30),
        (959, 270, 5),
        (1055, 1488, 19),
        (142, 1208, 15),
        (663, 65, 9),
        (996, 796, 6),
        (1271, 867, 21),
        (164, 39, 32),
        (1203, 905, 18),
        (1189, 959, 11),
        (1025, 437, 26),
    ], dtype=np.int64)

    actual = np.array([
        net.shortest_path_distance(origin, destination)
        for origin, destination in node_pairs_and_distances[:, :2]
    ], dtype=np.int64)

    expected = node_pairs_and_distances[:, 2]
    assert np.array_equal(actual, expected)

    sources = node_pairs_and_distances[:, 0].astype("int32")
    targets = node_pairs_and_distances[:, 1].astype("int32")
    raw_actual = net.shortest_path_distances_raw(sources, targets)
    vector_actual = net.shortest_path_distances(sources, targets)
    assert np.array_equal(raw_actual, expected)
    assert np.array_equal(raw_actual, vector_actual)

    assert net.shortest_path_distances_raw(
        np.array([], dtype="int32"), np.array([], dtype="int32")
    ).size == 0

    with pytest.raises(ValueError):
        net.shortest_path_distances_raw(sources.astype("int64"), targets)

    with pytest.raises(ValueError):
        net.shortest_path_distances_raw(sources[::2], targets[::2])


'''
# run this and watch the memory use in activity monitor
def test_memory_leak(nodes_and_edges):
    nodes, edges, edge_weights = nodes_and_edges

    # this kinda sucks, but internally node ids are indexes, not
    node_locations = pd.Series(np.arange(len(nodes)), index=nodes.index)
    edges["from"] = node_locations.loc[edges["from"]].values
    edges["to"] = node_locations.loc[edges["to"]].values

    for i in range(8000):
        print i
        net = cyaccess(
            nodes.index.values.astype('int32'),
            nodes.values,
            edges.values.astype('int32'),
            edge_weights.transpose().values,
            True
        )
'''
