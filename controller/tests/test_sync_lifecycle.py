"""End-to-end tests for NetPilot's synchronization status lifecycle (IN_SYNC, PENDING, OUT_OF_SYNC)."""

from concurrent.futures import ThreadPoolExecutor
import socket
import threading
import time
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import grpc

from controller.app.core.config import ControllerConfig
from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import DeviceCommunicationError
from controller.app.grpc.device_client import (
    GrpcDeviceClient,
    RemoteApplyResult,
    RemoteDeviceConfiguration,
    RemoteDeviceInfo,
)
from controller.app.main import create_app
from controller.app.models.controller import (
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
    SYNC_STATUS_PENDING,
)
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository
from controller.app.services.configuration_service import ConfigurationService
from controller.app.services.device_service import DeviceService
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import AppliedConfiguration, DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService as SimDeviceService
from shared.proto import device_pb2, device_pb2_grpc


def _start_sim_device(db_path, device_id, management_ip="127.0.0.1", port=0):
    cfg = DeviceConfig(
        device_id=device_id,
        management_ip=management_ip,
        grpc_port=50051,
        database_path=db_path,
    )
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(device_id=device_id, management_ip=management_ip))
    service = SimDeviceService(cfg, repo)
    server = DeviceGrpcServer(service, host="127.0.0.1", port=port, max_workers=4)
    bound_port = server.start()
    return repo, server, bound_port


def _wait_until(predicate, timeout: float = 5.0, interval: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError("Condition was not met before timeout.")


def test_onboarding_stores_existing_device_config_and_rejects_unverified_in_sync(tmp_path):
    db_path = tmp_path / "sim_preconfigured.db"
    repo, server, port = _start_sim_device(db_path, device_id="AP-PRE-01")
    repo.apply_configuration(
        AppliedConfiguration(
            device_name="Preconfigured-AP",
            mac_address="AA:BB:CC:DD:EE:01",
            ssid="Existing_WLAN",
            vlan_id=120,
            location="Lobby",
            device_type="Access Point",
            config_version=2,
            last_config_update="2026-12-18T10:00:00Z",
        )
    )

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_pre.db",
        grpc_timeout_seconds=2.0,
        device_grpc_port=port,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )
    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201
            body = reg.json()
            assert body["sync_state"]["sync_status"] == SYNC_STATUS_IN_SYNC
            assert body["desired_configuration"]["device_name"] == "Preconfigured-AP"
            assert body["desired_configuration"]["ssid"] == "Existing_WLAN"
            assert body["desired_configuration"]["vlan_id"] == 120
            assert body["desired_configuration"]["config_version"] == 2
    finally:
        server.stop(grace=1.0)
        repo.close()

    # If GetConfiguration verification fails (missing/inconsistent applied_version), do not mark IN_SYNC
    db = ControllerDatabase(tmp_path / "ctrl_unverified.db")
    db.initialize()
    try:
        dev_repo = DeviceRepository(db)
        grpc_mock = MagicMock()
        grpc_mock.get_device_info.return_value = RemoteDeviceInfo(
            device_id="AP-BAD-CFG",
            management_ip="127.0.0.99",
        )
        grpc_mock.get_configuration.return_value = RemoteDeviceConfiguration(
            device_name=None,
            mac_address=None,
            ssid=None,
            vlan_id=None,
            location=None,
            device_type=None,
            config_version=1,
            applied_version=None,
        )
        svc = DeviceService(dev_repo, grpc_mock)
        detail = svc.register_device("127.0.0.99")
        assert detail.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC
        assert "verification failed" in (detail.sync_state.last_error or "").lower()
    finally:
        db.close()


def test_five_devices_independent_lifecycle_pending_timeout_and_summary(tmp_path):
    """Verify AP-01..AP-05 start IN_SYNC, AP-01 transitions IN_SYNC->PENDING->OUT_OF_SYNC->IN_SYNC independently."""
    db = ControllerDatabase(tmp_path / "five_devices.db")
    db.initialize()
    try:
        device_repo = DeviceRepository(db)
        config_repo = ConfigurationRepository(db)

        apply_started = threading.Event()
        release_apply = threading.Event()
        behavior_mode = {"mode": "block_then_timeout"}  # block_then_timeout | missing_ack | success

        class _MockFiveClient:
            def get_device_info(self, management_ip: str):
                idx = management_ip.rsplit(".", 1)[-1][-1]
                return RemoteDeviceInfo(device_id=f"AP-0{idx}", management_ip=management_ip)

            def get_configuration(self, management_ip: str):
                return RemoteDeviceConfiguration(
                    device_name=None,
                    mac_address=None,
                    ssid=None,
                    vlan_id=None,
                    location=None,
                    device_type=None,
                    config_version=0,
                    applied_version=0,
                )

            def apply_configuration(self, management_ip: str, config):
                if management_ip == "172.20.0.11":
                    if behavior_mode["mode"] == "block_then_timeout":
                        apply_started.set()
                        release_apply.wait(timeout=3.0)
                        raise DeviceCommunicationError(
                            "gRPC ApplyConfiguration timed out after 5.0s."
                        )
                    if behavior_mode["mode"] == "missing_ack":
                        return RemoteApplyResult(
                            success=True,
                            applied_version=None,
                            message="Missing applied_version",
                        )
                    return RemoteApplyResult(
                        success=True,
                        applied_version=config.config_version,
                        message=f"Applied v{config.config_version}",
                    )
                return RemoteApplyResult(
                    success=True,
                    applied_version=config.config_version,
                    message="OK",
                )

        grpc_client = _MockFiveClient()
        device_service = DeviceService(device_repo, grpc_client)
        config_service = ConfigurationService(device_repo, config_repo, grpc_client)

        records = []
        for idx in range(1, 6):
            records.append(device_service.register_device(f"172.20.0.1{idx}"))

        summary0 = device_service.get_summary()
        assert summary0.total_devices == 5
        assert summary0.in_sync_devices == 5
        assert summary0.pending_devices == 0
        assert summary0.out_of_sync_devices == 0

        # Start AP-01 update in background thread and inspect PENDING while awaiting ack
        ap1_id = records[0].device.id
        errors_holder = []

        def _run_ap1_update():
            try:
                config_service.update_desired_configuration(ap1_id, {"ssid": "NetPilot_V1"})
            except Exception as exc:
                errors_holder.append(exc)

        worker = threading.Thread(target=_run_ap1_update)
        worker.start()
        assert apply_started.wait(timeout=2.0)

        # While AP-01 is awaiting acknowledgment: In Sync=4, Pending=1, Out of Sync=0
        summary_pending = device_service.get_summary()
        assert summary_pending.in_sync_devices == 4
        assert summary_pending.pending_devices == 1
        assert summary_pending.out_of_sync_devices == 0
        assert device_repo.get_device_detail(ap1_id).sync_state.sync_status == SYNC_STATUS_PENDING
        for other in records[1:]:
            assert (
                device_repo.get_device_detail(other.device.id).sync_state.sync_status
                == SYNC_STATUS_IN_SYNC
            )

        # Release AP-01 gRPC call to simulate timeout -> OUT_OF_SYNC
        release_apply.set()
        worker.join(timeout=3.0)
        assert len(errors_holder) == 1
        assert isinstance(errors_holder[0], DeviceCommunicationError)

        summary_timeout = device_service.get_summary()
        assert summary_timeout.in_sync_devices == 4
        assert summary_timeout.pending_devices == 0
        assert summary_timeout.out_of_sync_devices == 1
        assert device_repo.get_device_detail(ap1_id).sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC
        for other in records[1:]:
            assert (
                device_repo.get_device_detail(other.device.id).sync_state.sync_status
                == SYNC_STATUS_IN_SYNC
            )

        # Missing acknowledgment (applied_version=None) must also stay OUT_OF_SYNC
        behavior_mode["mode"] = "missing_ack"
        missing_ack_res = config_service.resynchronize_device(ap1_id)
        assert missing_ack_res is not None
        assert missing_ack_res.applied is False
        assert missing_ack_res.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC

        # Successful retry -> OUT_OF_SYNC -> PENDING -> IN_SYNC
        behavior_mode["mode"] = "success"
        ok_res = config_service.resynchronize_device(ap1_id)
        assert ok_res is not None
        assert ok_res.applied is True
        assert ok_res.sync_state.sync_status == SYNC_STATUS_IN_SYNC

        summary_final = device_service.get_summary()
        assert summary_final.total_devices == 5
        assert summary_final.in_sync_devices == 5
        assert summary_final.pending_devices == 0
        assert summary_final.out_of_sync_devices == 0
    finally:
        db.close()


def test_real_grpc_timeout_marks_device_out_of_sync(tmp_path):
    """Verify real gRPC DEADLINE_EXCEEDED transitions PENDING -> OUT_OF_SYNC."""

    class _HangingApplyServicer(device_pb2_grpc.DeviceServiceServicer):
        def GetDeviceInfo(self, request, context):
            return device_pb2.DeviceInfoResponse(
                device_id="AP-TIMEOUT",
                management_ip="127.0.0.1",
            )

        def GetConfiguration(self, request, context):
            return device_pb2.GetConfigurationResponse(
                configuration=device_pb2.DeviceConfiguration(config_version=0),
                applied_version=0,
            )

        def ApplyConfiguration(self, request, context):
            time.sleep(0.5)
            return device_pb2.ApplyConfigurationResponse(
                success=True,
                applied_version=request.configuration.config_version,
                message="Too late",
            )

    grpc_server = grpc.server(ThreadPoolExecutor(max_workers=2))
    device_pb2_grpc.add_DeviceServiceServicer_to_server(_HangingApplyServicer(), grpc_server)
    port = grpc_server.add_insecure_port("127.0.0.1:0")
    grpc_server.start()

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_timeout.db",
        grpc_timeout_seconds=0.15,
        device_grpc_port=port,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201
            rec_id = reg.json()["id"]
            assert reg.json()["sync_state"]["sync_status"] == SYNC_STATUS_IN_SYNC

            resp = client.put(
                f"/api/devices/{rec_id}/config",
                json={"ssid": "Timeout_SSID"},
            )
            assert resp.status_code == 502
            assert resp.json()["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
            assert resp.json()["config_version"] == 1

            detail = client.get(f"/api/devices/{rec_id}").json()
            assert detail["sync_state"]["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
            assert "timed out" in (detail["sync_state"]["last_error"] or "").lower()
    finally:
        grpc_server.stop(grace=1.0)


def test_concurrent_newer_update_is_not_overwritten_by_stale_inflight_ack_or_failure(tmp_path):
    """If v2 is saved while v1 gRPC is in flight, v1's ack or error must not corrupt v2."""
    db = ControllerDatabase(tmp_path / "concurrent_versions.db")
    db.initialize()
    try:
        device_repo = DeviceRepository(db)
        config_repo = ConfigurationRepository(db)

        v1_in_flight = threading.Event()
        allow_v1_finish = threading.Event()

        class _ConcurrentMockClient:
            def apply_configuration(self, management_ip: str, config):
                if config.config_version == 1:
                    v1_in_flight.set()
                    allow_v1_finish.wait(timeout=3.0)
                    return RemoteApplyResult(
                        success=True,
                        applied_version=1,
                        message="Late ack for v1",
                    )
                return RemoteApplyResult(
                    success=True,
                    applied_version=config.config_version,
                    message=f"Ack v{config.config_version}",
                )

        service = ConfigurationService(device_repo, config_repo, _ConcurrentMockClient())
        dev = device_repo.create_device_with_initial_state(
            device_id="AP-CONC",
            management_ip="127.0.0.50",
            initial_sync_status=SYNC_STATUS_IN_SYNC,
        )
        rec_id = dev.device.id

        t1_outcomes = []

        def _push_v1():
            t1_outcomes.append(
                service.update_desired_configuration(rec_id, {"ssid": "V1_SSID"})
            )

        t1 = threading.Thread(target=_push_v1)
        t1.start()
        assert v1_in_flight.wait(timeout=2.0)

        # Save v2 while v1 is still waiting on gRPC
        v2_outcomes = []

        def _push_v2():
            v2_outcomes.append(
                service.update_desired_configuration(rec_id, {"ssid": "V2_SSID"})
            )

        t2 = threading.Thread(target=_push_v2)
        t2.start()

        # Wait until v2 is persisted as PENDING in SQLite while v1 is still blocked
        _wait_until(
            lambda: device_repo.get_device_detail(rec_id).configuration.config_version == 2
        )
        assert device_repo.get_device_detail(rec_id).sync_state.sync_status == SYNC_STATUS_PENDING

        # Allow v1 late ack to finish -> must NOT mark v2 IN_SYNC, then v2 pushes & marks IN_SYNC
        allow_v1_finish.set()
        t1.join(timeout=3.0)
        t2.join(timeout=3.0)

        assert t1_outcomes[0].applied is False
        assert "superseded" in t1_outcomes[0].message.lower()
        assert v2_outcomes[0].applied is True
        assert v2_outcomes[0].configuration.config_version == 2
        assert v2_outcomes[0].configuration.ssid == "V2_SSID"
        assert v2_outcomes[0].sync_state.sync_status == SYNC_STATUS_IN_SYNC
    finally:
        db.close()


def test_resync_lifecycle_tracks_out_of_sync_pending_in_sync_and_failed_retry(tmp_path):
    """Verify OUT_OF_SYNC -> PENDING -> OUT_OF_SYNC on failed retry and -> IN_SYNC on success."""
    db = ControllerDatabase(tmp_path / "resync_states.db")
    db.initialize()
    try:
        device_repo = DeviceRepository(db)
        config_repo = ConfigurationRepository(db)

        observed_statuses_during_apply = []
        mode = {"result": "fail"}

        class _TrackingClient:
            def get_configuration(self, management_ip: str):
                return RemoteDeviceConfiguration(
                    device_name=None,
                    mac_address=None,
                    ssid="Old_SSID",
                    vlan_id=10,
                    location=None,
                    device_type=None,
                    config_version=1,
                    applied_version=1,
                )

            def apply_configuration(self, management_ip: str, config):
                observed_statuses_during_apply.append(
                    device_repo.get_device_detail(rec_id).sync_state.sync_status
                )
                if mode["result"] == "fail":
                    raise DeviceCommunicationError("Retry timed out")
                return RemoteApplyResult(
                    success=True,
                    applied_version=config.config_version,
                    message="Synced",
                )

        dev = device_repo.create_device_with_initial_state(
            device_id="AP-RESYNC",
            management_ip="127.0.0.60",
            initial_sync_status=SYNC_STATUS_IN_SYNC,
        )
        rec_id = dev.device.id
        device_repo.record_health_status_transition(rec_id, HEALTH_STATUS_ONLINE, "Echo ok")

        svc = ConfigurationService(device_repo, config_repo, _TrackingClient())

        # Offline updates: NetPilot_V1 -> VLAN 100 -> NetPilot_V2 (pushes latest v4 on recovery)
        device_repo.record_health_status_transition(rec_id, HEALTH_STATUS_OFFLINE, "Down")
        svc.update_desired_configuration(rec_id, {"ssid": "NetPilot_V1"})
        svc.update_desired_configuration(rec_id, {"vlan_id": 100})
        last_offline = svc.update_desired_configuration(rec_id, {"ssid": "NetPilot_V2"})
        assert last_offline.configuration.config_version == 3
        assert last_offline.configuration.ssid == "NetPilot_V2"
        assert last_offline.configuration.vlan_id == 100
        assert last_offline.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC

        # Failed retry: OUT_OF_SYNC -> PENDING during push -> OUT_OF_SYNC
        res_fail = svc.resynchronize_device(rec_id)
        assert res_fail is not None
        assert res_fail.applied is False
        assert res_fail.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC
        assert observed_statuses_during_apply[-1] == SYNC_STATUS_PENDING

        # Successful retry: OUT_OF_SYNC -> PENDING during push -> IN_SYNC with latest config
        mode["result"] = "ok"
        res_ok = svc.resynchronize_device(rec_id)
        assert res_ok is not None
        assert res_ok.applied is True
        assert res_ok.configuration.ssid == "NetPilot_V2"
        assert res_ok.configuration.vlan_id == 100
        assert res_ok.configuration.config_version == 3
        assert res_ok.sync_state.sync_status == SYNC_STATUS_IN_SYNC
        assert observed_statuses_during_apply[-1] == SYNC_STATUS_PENDING
    finally:
        db.close()
