"""Protocol tests. Run: python -m pytest tests"""

import asyncio
import json
import pathlib
import sys
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "custom_components" / "ecoforest_ecoair_egw24"))

import protocol as p  # noqa: E402

# Real response from an ecoAIR on EGW24_V01.12 (op 2103, DHW page).
OP2103_ECOAIR = (
    "error_2103=0\nADS=000A\nAMS=0334\nATSH=02BC\nAO=0032\nAS=01C2\nATH=0000\nAHL=0003\n"
    "ATSL=028A\nAML=0000\nRO=0014\nRC=01D6\nRH1=0018\nRH2=0018\nRH3=0018\nRH4=0018\n"
    "RM1=003C\nRM2=003C\nRM3=003C\nRM4=003C\nRT=0000\nDOHO=001E\nDOISO=0064\n0"
)
# Real rejection of a generic register read on the same gateway.
OP2002_REJECTED = "error_2002=-4\n-4"

# EGW24 captures from an ecoGEO (bytestorm/ecoforest_ecogeo PR #21) -- same
# protocol and positions, different machine.
G2 = {
    2148: "error_2148=0\n0001\n001A\n0005\n0010\n000E\n0007\n0001\n0000\n0001\n0002\n0000\n0000\n0002\n0000\n0000\n0000\n0328\n031C\n000B\n0062\n0011\n0102\n0041\n00D8\n00B7\n0000\n0000\n0001\n0000\n0000\n0000\n0000\n0002\n0002\n0000\n0000\n0",
    2149: "error_2149=0\n0014\n0000\n0068\n000F\n0001\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0046\n009A\n0048\n0032\n018F\n0B3A\n01FF\n002B\n0118\n001D\n0000\n0002\n0000\n0000\n03E8\n0",
    2151: "error_2151=0\n00D2\n0000\n0000\n0000\n0000\n0000\nD8F1\n00DD\n0000\n0000\n0000\n0000\n0000\n0000\n0000\n0074\n0000\n0000\n0000\n0000\n0059\n012C\n0032\n0059\n0047\n0032\nFC19\n0032\nD90F\n0000\n0000\n01D6\n0000\n0000\n0",
    1079: "error_get_alarmas=0\nget_alarmas=N\n0",
    2137: "error_2137=0\nDIEH=0000\nDDBEH=0000\nDBEH=0000\nDAU=0000\nDA=0000\nDH=0064\nDP=0000\nDAC=012C\nDPC=0000\nDE=00C8\n0000\n0000\n0000\nDCI=0000\nDAAB=0000\n0",
    2140: "error_2140=0\nMAU=0000\nMD=0000\nMH=0258\nMP=0000\nMAC=04B0\nMPC=0000\nME=01F4\n0000\n0000\nMIEH=0000\nMDEH=0000\nMBEH=0000\n0000\nMCI=0000\nMAAB=0000\n0",
}


def test_parse_keyed_real_ecoair():
    fields = p.parse_response(2103, OP2103_ECOAIR)
    assert len(fields) == 22
    assert fields[4] == p.Field("AS", "01C2")
    assert p.tenths(fields[4].raw) == 45.0  # DHW setpoint shown by the gateway


def test_rejected_generic_read_raises():
    with pytest.raises(p.EcoforestResponseError, match="-4"):
        p.parse_response(2002, OP2002_REJECTED)


@pytest.mark.parametrize("text", ["", "<html>login</html>", "error_2148=0\n0001", "error_2148=0\n0001\n1"])
def test_malformed_responses_raise(text):
    with pytest.raises(p.EcoforestResponseError):
        p.parse_response(2148, text)


def test_crlf_and_trailing_blank_lines():
    assert p.parse_response(1079, "error_get_alarmas=0\r\nget_alarmas=N\r\n0\r\n\r\n") == [p.Field("get_alarmas", "N")]


def test_signed_and_missing_probe():
    assert p.signed("FFFF") == -1
    assert p.tenths("FFF6") == -1.0
    assert p.tenths("D8F1") is None  # -999.9 = probe not connected


def _blocks():
    return {op: p.parse_response(op, text) for op, text in G2.items()}


def test_decode_g2_capture():
    v = {k: s.decode(_blocks()) for k, s in p.SENSORS.items()}
    assert v["outdoor_temperature"] == 25.8  # 0x0102
    assert v["circuit_return_temperature"] == 9.8
    assert v["circuit_pressure"] == 1.1
    # pu = 0x14 -> 0.1 kW steps; heat 0, electric 0x0F = 1.5 kW
    assert v["electric_power"] == 1500
    assert v["heating_power"] == 0
    assert v["cooling_power"] == 10400
    assert v["cop"] is None  # no heating output -> no COP
    assert v["compressor_speed"] == 2874
    assert v["suction_pressure"] == 7.0
    assert v["dhw_temperature"] is None  # D90F = -996.9: probe absent on that unit
    assert v["dhw_setpoint"] is None  # FC19 = -99.9: unused on that unit
    assert v["buffer_temperature_heating"] == 8.9
    assert v["alarm"] == "N"
    # energy unit flag (DAU/MAU) is 0 in this capture -> not guessed
    assert v["energy_electric_month"] is None


def test_power_unit_watts():
    blocks = _blocks()
    fields = list(blocks[2149])
    fields[0] = p.Field(None, "000A")  # pu = 1 -> W
    blocks[2149] = fields
    assert p.SENSORS["electric_power"].decode(blocks) == 15


def test_missing_block_gives_none():
    assert all(s.decode({}) is None for s in p.SENSORS.values())


def test_only_whitelisted_operations_are_sent():
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(200, text=G2[1079])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = p.EasynetClient(http, "https://gw:8000/", "sn", "pw")
            for op in (2011, 2012, 2002, 2001):
                with pytest.raises(ValueError):
                    await client.read(op)
            await client.read(1079)

    asyncio.run(run())
    assert sent == ["idOperacion=1079"]


def test_snapshot_tolerates_missing_optional_blocks_and_retries():
    calls = []

    def handler(request):
        op = int(request.content.decode().split("=")[1])
        calls.append(op)
        if op not in G2 or op in (2137, 2140):
            return httpx.Response(200, text=f"error_{op}=-4\n-4")
        return httpx.Response(200, text=G2[op])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = p.EasynetClient(http, "https://gw:8000", "sn", "pw")
            p.asyncio.sleep = _no_sleep
            return await client.snapshot()

    snap = asyncio.run(run())
    slow = {*p.POLL_SECTIONS["settings"][0], *p.POLL_SECTIONS["history"][0]}
    assert snap.failed_operations[:3] == [2153, 2137, 2140]
    assert set(snap.failed_operations[3:]) == slow
    assert snap.values["energy_electric_today"] is None
    assert snap.values["outdoor_temperature"] == 25.8
    assert calls.count(2137) == 2  # one retry


def test_required_block_failure_raises():
    def handler(request):
        return httpx.Response(200, text="error_2148=-4\n-4")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            p.asyncio.sleep = _no_sleep
            await p.EasynetClient(http, "https://gw:8000", "sn", "pw").snapshot()

    with pytest.raises(p.EcoforestResponseError):
        asyncio.run(run())


def test_auth_error():
    async def run():
        transport = httpx.MockTransport(lambda r: httpx.Response(401))
        async with httpx.AsyncClient(transport=transport) as http:
            await p.EasynetClient(http, "https://gw:8000", "sn", "pw").read(2148)

    with pytest.raises(p.EcoforestAuthError):
        asyncio.run(run())


async def _no_sleep(_):
    return None


def _ecoair():
    import json
    data = json.loads((pathlib.Path(__file__).parent / "fixtures" / "ecoair_egw24_v01_12.json").read_text())
    return {int(op): p.parse_response(int(op), text) for op, text in data["responses"].items()}


def test_real_ecoair_capture():
    """ecoAIR on EGW24_V01.12. Expected values cross-checked for physical consistency."""
    v = {k: s.decode(_ecoair()) for k, s in p.SENSORS.items()}
    assert v["outdoor_temperature"] == 3.8
    assert (v["circuit_supply_temperature"], v["circuit_return_temperature"]) == (42.6, 37.8)
    assert v["heating_setpoint_dg1"] == 41.8
    # pu = 0x0A -> watts
    assert (v["heating_power"], v["electric_power"], v["cop"]) == (6346, 1483, 4.28)
    # refrigerant circuit: superheat = suction temp - evaporation temp
    assert v["superheat"] == round(v["suction_temperature"] - v["evaporation_temperature"], 1) == 3.7
    assert v["compressor_speed"] == 2509
    assert v["fan_speed"] == 100.0  # confirmed on the unit: fan running at 100 %
    # no DHW on this unit: probe/setpoint markers -> unavailable
    assert v["dhw_temperature"] is None and v["dhw_setpoint"] is None
    # energy, unit flag 20 -> 0.1 kWh
    assert (v["energy_heating_month"], v["energy_electric_month"]) == (383.9, 105.1)
    assert (v["energy_heating_today"], v["energy_electric_today"]) == (86.8, 24.1)
    assert v["alarm"] == "N"


def test_gateway_url():
    sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "custom_components" / "ecoforest_ecoair_egw24"))
    import url

    assert url.gateway_url({"protocol": "https", "host": "10.1.15.151", "port": 8000}) == "https://10.1.15.151:8000"
    assert url.gateway_url({"host": "https://10.1.15.151:8000/"}) == "https://10.1.15.151:8000"  # pre-0.3.1 entries
    assert url.valid_host("10.1.15.151") and url.valid_host("easynet.lan")
    for bad in ("http://10.1.15.151", "10.1.15.151:8000", "10.1.15.151/", "", " "):
        assert not url.valid_host(bad)


def test_real_ecoair_compressor_page():
    """Op 2153, checked against the EasyNet web UI shown at the same time."""
    v = {k: s.decode(_ecoair()) for k, s in p.SENSORS.items()}
    assert v["compressor_hours"] == 476  # UI: 000475 h about an hour earlier
    assert v["compressor_starts"] == 25  # UI: 00000025
    assert v["compressor_starts_per_hour"] == 0.053  # UI: 0.053
    assert v["inverter_temperature"] == 39  # UI: 39 °C
    assert v["evaporator_delta_t"] == 5.5  # UI: 5.4 °C (DT Wärmetauscher)
    assert v["frost_level"] == 68.5


def test_joined_counters():
    blocks = {2153: [p.Field(None, "0000")] * 2 + [p.Field(None, "0001"), p.Field(None, "0002")]
              + [p.Field(None, "0000")] * 23 + [p.Field(None, "0002"), p.Field(None, "000F")]}
    assert p.SENSORS["compressor_starts"].decode(blocks) == 10002
    assert p.SENSORS["compressor_hours"].decode(blocks) == 2015


def test_operating_mode_and_defrost():
    blocks = _ecoair()
    assert p.SENSORS["operating_mode"].decode(blocks) == "heating"  # index 26 = 1 in the capture
    assert p.BINARY_SENSORS["defrost"].decode(blocks) is False
    fields = list(blocks[2148])
    fields[26] = p.Field(None, "0004")  # heating flag = 4 -> defrosting (web UI shows the defrost icon)
    blocks[2148] = fields
    assert p.SENSORS["operating_mode"].decode(blocks) == "defrost"
    assert p.BINARY_SENSORS["defrost"].decode(blocks) is True
    assert p.SENSORS["operating_mode"].decode({}) is None


def _ecoair_in(month):
    blocks = _ecoair()
    blocks[p.CONTEXT_MONTH] = [p.Field(None, str(month))]
    return blocks


def test_real_ecoair_settings_and_history():
    """Ops 2107-2110, 2141/2143/2154 from the live unit, checked against the EasyNet UI and the owner's settings."""
    blocks = _ecoair_in(12)
    v = {k: s.decode(blocks) for k, s in p.SENSORS.items()}
    b = {k: s.decode(blocks) for k, s in p.BINARY_SENSORS.items()}
    assert v["heating_cutoff_temperature"] == 21.0  # UI: Stop Temperatur Heizen 21.0
    assert (v["night_mode_start"], v["night_mode_end"]) == ("22:00", "04:00")  # owner's night mode
    assert (v["night_mode_compressor_max"], v["night_mode_fan_max"]) == (60.0, 60.0)  # owner: max 60 %
    assert b["night_mode"] is True and b["heating_enabled"] is True
    assert b["heating_demand"] is True  # UI: consumption demand SG1
    assert (v["heat_pump_state"], v["program"]) == ("on", "winter")
    # heating curve 55 °C at -10 °C, base point 20/20 (owner's setting)
    assert (v["heating_curve_design_outdoor"], v["heating_curve_design_supply"]) == (-10.0, 55.0)
    assert v["heating_curve_room_temperature"] == 20.0
    # the controller's flow setpoints follow this curve with radiator exponent n = 1.3
    curve = lambda t_out: round(20 + (55 - 20) * ((20 - t_out) / 30) ** (1 / 1.3), 1)
    assert (curve(3.8), curve(4.3)) == (41.8, 41.3)  # EasyNet showed 41.8 / 41.3 °C at these outdoor temps
    assert v["heating_setpoint_dg1"] == curve(3.8)
    # November from the history, December running
    assert v["energy_heating_last_month"] == 2609.5
    assert v["energy_electric_last_month"] == 688.1
    assert v["energy_pumps_last_month"] == 68.9
    assert v["spf_last_month"] == 3.79  # pumps not counted on this unit (op 2149 index 31 = 0)
    assert v["energy_heating_12_months"] == round(2609.5 + 383.9, 1)
    assert v["energy_electric_12_months"] == round(688.1 + 105.1, 1)
    assert v["spf_month"] == round(383.9 / 105.1, 2)
    assert v["energy_pumps_month"] == 8.5 and v["energy_pumps_today"] == 1.9
    assert v["energy_heater_month"] == 0.0  # heater unit flag 10 = Wh; heater unused


def test_last_month_wraps_to_december():
    assert p.SENSORS["energy_heating_last_month"].decode(_ecoair_in(1)) == 0.0  # December slot


def test_pumps_counted_when_controller_says_so():
    blocks = _ecoair_in(12)
    fields = list(blocks[2149]); fields[31] = p.Field(None, "0001"); blocks[2149] = fields
    assert p.SENSORS["spf_last_month"].decode(blocks) == round(2609.5 / (688.1 + 68.9), 2)


def _fixture_handler(calls):
    data = json.loads((pathlib.Path(__file__).parent / "fixtures" / "ecoair_egw24_v01_12.json").read_text())["responses"]

    def handler(request):
        op = int(request.content.decode().split("=")[1])
        calls.append(op)
        return httpx.Response(200, text=data[str(op)])

    return handler


def test_section_intervals_are_configurable(monkeypatch):
    calls = []
    clock = [1000.0]

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_fixture_handler(calls))) as http:
            p.asyncio.sleep = _no_sleep
            client = p.EasynetClient(
                http, "https://gw:8000", "sn", "pw", intervals={"alarms": 120, "settings": 60}
            )
            for _ in range(5):  # polls at 0, 30, 60, 90, 120 s
                snap = await client.snapshot()
                clock[0] += 30.0
            return snap

    monkeypatch.setattr(p, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    snap = asyncio.run(run())
    assert calls.count(2148) == 5
    assert calls.count(1079) == 2      # 0 and 120 s
    assert calls.count(2107) == 3      # 0, 60, 120 s
    assert calls.count(2153) == 3      # default 60 s
    assert calls.count(2141) == 1      # default 1 h
    assert snap.values["heating_cutoff_temperature"] == 21.0


def test_stale_section_values_expire(monkeypatch):
    calls, clock = [], [0.0]
    fail = {"on": False}
    inner = _fixture_handler(calls)

    def handler(request):
        if fail["on"] and request.content.decode().endswith("=1079"):
            return httpx.Response(200, text="error_1079=-4\n-4")
        return inner(request)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            p.asyncio.sleep = _no_sleep
            client = p.EasynetClient(http, "https://gw:8000", "sn", "pw")
            await client.snapshot()
            fail["on"] = True
            clock[0] = 60.0
            kept = await client.snapshot()
            clock[0] = 120.0
            dropped = await client.snapshot()
            return kept, dropped

    monkeypatch.setattr(p, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    kept, dropped = asyncio.run(run())
    assert 1079 in kept.raw and 1079 in kept.failed_operations
    assert 1079 not in dropped.raw


def test_slow_operations_are_cached():
    calls = []
    data = json.loads((pathlib.Path(__file__).parent / "fixtures" / "ecoair_egw24_v01_12.json").read_text())["responses"]

    def handler(request):
        op = int(request.content.decode().split("=")[1])
        calls.append(op)
        return httpx.Response(200, text=data[str(op)])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            p.asyncio.sleep = _no_sleep
            client = p.EasynetClient(http, "https://gw:8000", "sn", "pw")
            first = await client.snapshot()
            second = await client.snapshot()
            return first, second

    first, second = asyncio.run(run())
    assert calls.count(2107) == 1 and calls.count(2141) == 1 and calls.count(2148) == 2
    assert second.values["heating_cutoff_temperature"] == 21.0  # served from cache


def test_entity_documentation_is_complete_and_current():
    import subprocess
    script = pathlib.Path(__file__).parents[1] / "scripts" / "gen_entities_doc.py"
    result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_dashboard_uses_documented_entities():
    import re
    root = pathlib.Path(__file__).parents[1]
    documented = set(re.findall(r"`((?:binary_)?sensor\.ecoforest_ecoair_\w+)`", (root / "docs" / "entities.md").read_text()))
    used = set(re.findall(r"(?:binary_)?sensor\.ecoforest_ecoair_\w+", (root / "dashboard" / "ecoair_dashboard.yaml").read_text()))
    assert used and used <= documented, sorted(used - documented)
