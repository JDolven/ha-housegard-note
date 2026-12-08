"""Standalone tests for the Hekr relay (no Home Assistant needed): python tests/test_protocol.py"""
import asyncio, json, sys, importlib.util, logging, pathlib
logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
spec = importlib.util.spec_from_file_location("protocol", pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "housegard_note" / "protocol.py")
p = importlib.util.module_from_spec(spec); sys.modules["protocol"] = p; spec.loader.exec_module(p)

assert p.parse_status("041BAAB4").battery == 27 and p.parse_status("041BAAB4").signal == 4
assert p.parse_status("041baab4").normal
assert not p.parse_status("FFFFFFFF").online
assert p.parse_status("xyz") is None and p.parse_status("0102") is None and p.parse_status(None) is None
assert json.loads(p.local_response({"msgId": 1, "action": "heartbeat"})) == {"msgId":1,"action":"heartbeatResp","code":200,"desc":"success"}
assert p.local_response({"action": "devSendResp"}) is None
assert p.mask_secrets({"params": {"ctrlKey": "abc", "x": 1}}) == {"params": {"ctrlKey": "***", "x": 1}}
assert p.mask_secrets({"token": "t", "tokenType": 2}) == {"token": "***", "tokenType": 2}
sp = p.LineSplitter(); assert sp.feed(b'{"a":1}\n{"b"') == [(b'{"a":1}\n', {"a":1})]; assert sp.feed(b':2}\n')[0][1] == {"b":2}

HUB_MSG = b'{"msgId" : 5,"action" : "devSend","params" : {"devTid" : "ST_x","appTid" :  [],"data" : {"cmdId" : 19,"device_ID" : 3,"device_name" : "0013","device_status" : "041BAAB4" }}}\n'

async def main():
    msgs, states = [], []
    cloud_rx = []
    async def cloud(r, w):
        sp = p.LineSplitter()
        while d := await r.read(4096):
            cloud_rx.append(d)
            for _raw, m in sp.feed(d):
                if m:
                    w.write(p.encode({"msgId": m["msgId"], "action": m["action"]+"Resp", "code": 200, "desc": "success"}))
                    # send a split appSend to test whole-line forwarding
                    w.write(b'{"msgId":0,"action":"appSend","params":{"ctrlKey":"K","appTid":"A","data":'); await w.drain(); await asyncio.sleep(0.05)
                    w.write(b'{"cmdId":29,"device_status":"0002"}}}\n'); await w.drain()
    csrv = await asyncio.start_server(cloud, "127.0.0.1", 18383)
    relay = p.HekrRelay("127.0.0.1", 18384, "127.0.0.1", 18383, lambda d, m: msgs.append((d, m)), lambda h, c: states.append((h, c)), cloud_retry=0.5)
    await relay.start()

    # 1) with the cloud reachable
    r, w = await asyncio.open_connection("127.0.0.1", 18384)
    w.write(HUB_MSG[:50]); await w.drain(); await asyncio.sleep(0.05); w.write(HUB_MSG[50:]); await w.drain()
    l1 = await asyncio.wait_for(r.readline(), 2); l2 = await asyncio.wait_for(r.readline(), 2)
    assert json.loads(l1)["action"] == "devSendResp", l1
    assert json.loads(l2)["params"]["data"]["cmdId"] == 29, l2
    assert b"".join(cloud_rx) == HUB_MSG, "the cloud must receive the bytes unchanged"
    assert relay.cloud_connected and relay.hub_connected
    assert relay.send_to_hub({"msgId": 0, "action": "appSend", "params": {"data": {"cmdId": 29}}})
    l3 = await asyncio.wait_for(r.readline(), 2); assert json.loads(l3)["params"]["data"]["cmdId"] == 29
    assert [d for d, _ in msgs] == ["hub", "cloud", "cloud"], msgs
    w.close(); await asyncio.sleep(0.1)
    assert not relay.hub_connected
    print("OK 1: relay via cloud")

    # 2) cloud gone -> local replies, then the cloud returns -> hub is disconnected
    csrv.close(); await csrv.wait_closed()
    r, w = await asyncio.open_connection("127.0.0.1", 18384)
    w.write(b'{"msgId" : 1,"action" : "heartbeat" }\n'); await w.drain()
    l = await asyncio.wait_for(r.readline(), 2)
    assert json.loads(l) == {"msgId":1,"action":"heartbeatResp","code":200,"desc":"success"}, l
    assert relay.hub_connected and not relay.cloud_connected
    print("OK 2: local replies without cloud")
    csrv = await asyncio.start_server(cloud, "127.0.0.1", 18383)
    eof = await asyncio.wait_for(r.read(), 3); assert eof == b""
    print("OK 3: hub disconnected when the cloud returned")

    # 4) a new connection replaces the old one
    r1, w1 = await asyncio.open_connection("127.0.0.1", 18384); await asyncio.sleep(0.1)
    r2, w2 = await asyncio.open_connection("127.0.0.1", 18384); await asyncio.sleep(0.1)
    assert await asyncio.wait_for(r1.read(), 2) == b"" and relay.hub_connected
    print("OK 4: new connection replaces the old one")
    await relay.stop(); csrv.close()
    print("ALL OK")
asyncio.run(main())
