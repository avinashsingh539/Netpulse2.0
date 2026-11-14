from agent.collector import _classify


def test_kernel_debug_adapter_is_system_not_physical_ethernet():
    assert _classify("Ethernet (Kernel Debugger)", "Microsoft Kernel Debug Network Adapter") == ("special", "system", False)


def test_wan_miniport_is_system():
    assert _classify("WAN Miniport (IKEv2)", "WAN Miniport") == ("special", "system", False)


def test_virtualbox_is_virtual_before_ethernet_name_match():
    assert _classify("Ethernet 2", "VirtualBox Host-Only Ethernet Adapter") == ("virtual", "virtual", True)


def test_real_wifi_and_ethernet_are_physical():
    assert _classify("Wi-Fi", "Realtek 8822CE Wireless LAN 802.11ac PCI-E NIC") == ("wifi", "physical", False)
    assert _classify("Ethernet", "Intel(R) Ethernet Controller") == ("ethernet", "physical", False)
