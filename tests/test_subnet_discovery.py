from server.subnet_discovery import ipv4_associations


def test_uses_reported_prefix_or_mask_and_never_guesses_a_default_prefix():
    result = ipv4_associations(
        ["10.61.1.63", "192.168.56.1", "172.20.1.5"],
        [24, None, None],
        [None, "255.255.255.0", None],
    )

    assert [(item["cidr"], item["status"]) for item in result] == [
        ("10.61.1.0/24", "eligible"),
        ("192.168.56.0/24", "eligible"),
        (None, "unknown"),
    ]


def test_classifies_loopback_link_local_and_rejects_noncontiguous_mask():
    result = ipv4_associations(
        ["127.0.0.1", "169.254.1.5", "10.1.2.3"],
        [8, 16, None],
        ["255.0.0.0", "255.255.0.0", "255.0.255.0"],
    )

    assert [item["status"] for item in result] == [
        "loopback", "link_local", "unknown",
    ]
    assert [item["prefix_length"] for item in result] == [8, 16, None]
