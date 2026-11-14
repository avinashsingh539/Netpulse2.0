from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class InterfaceInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    type: Literal["ethernet", "wifi", "virtual", "special", "other"] = "other"
    link_status: Literal["up", "down", "unknown"] = "unknown"
    ip_address: str | None = None
    gateway: str | None = None
    dns_servers: list[str] = Field(default_factory=list)
    is_virtual: bool = False
    category: Literal["physical", "virtual", "system", "unknown"] = "unknown"
    monitoring_intent: Literal["expected", "unused", "unknown", "not_applicable"] = "unknown"
    mac_address: str | None = None
    hardware_interface: bool | None = None
    interface_index: int | None = None
    gateway_reachable: bool | None = None
    dns_resolved: bool | None = None
    latency_ms: float | None = Field(default=None, ge=0, le=600000)
    packet_loss_pct: float | None = Field(default=None, ge=0, le=100)
    probe_packets_sent: int | None = Field(default=None, ge=0)
    probe_packets_received: int | None = Field(default=None, ge=0)
    bytes_sent: int | None = Field(default=None, ge=0)
    bytes_received: int | None = Field(default=None, ge=0)
    bytes_sent_per_sec: float | None = Field(default=None, ge=0)
    bytes_received_per_sec: float | None = Field(default=None, ge=0)


class ConnectivityInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dns_test_name: str | None = None
    system_dns_resolved: bool | None = None
    primary_interface: str | None = None
    external_target: str | None = None
    internet_status: Literal["not_verified", "working", "degraded", "unavailable"] = "not_verified"
    simulated_failure: bool | None = None


class NetworkInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ip_address: str | None = None
    mac_address: str | None = None
    gateway: str | None = None
    dns_server: str | None = None
    interface_name: str | None = None
    interface_status: Literal["up", "down", "unknown"] = "unknown"


class Metrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gateway_reachable: bool | None = None
    dns_resolved: bool | None = None
    latency_ms: float | None = Field(default=None, ge=0, le=600000)
    packet_loss_pct: float | None = Field(default=None, ge=0, le=100)
    probe_packets_sent: int | None = Field(default=None, ge=0)
    probe_packets_received: int | None = Field(default=None, ge=0)
    bytes_sent_per_sec: float | None = Field(default=None, ge=0)
    bytes_received_per_sec: float | None = Field(default=None, ge=0)
    bytes_sent: int | None = Field(default=None, ge=0)
    bytes_received: int | None = Field(default=None, ge=0)
    probe_target: str | None = None
    dns_test_name: str | None = None


class AgentReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    timestamp: datetime
    network: NetworkInfo
    metrics: Metrics
    interfaces: list[InterfaceInfo] = Field(default_factory=list)
    connectivity: ConnectivityInfo = Field(default_factory=ConnectivityInfo)
