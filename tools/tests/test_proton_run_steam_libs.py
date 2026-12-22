from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest import mock


BIN = Path(__file__).resolve().parents[1] / "linuxfs/overlay/usr/local/bin"
RUN = runpy.run_path(str(BIN / "droiddeck-proton-run"))["main"].__globals__


def pe(*strings):
    """A small native PE image (with a non-empty resource directory) that carries the strings."""
    body = b"".join(value + b"\0" for value in strings)
    dos = bytearray(0x80)
    dos[:2] = b"MZ"
    dos[0x3C:0x40] = (0x80).to_bytes(4, "little")
    header = b"PE\0\0" + (0x14C).to_bytes(2, "little") + (1).to_bytes(2, "little") + bytes(12) \
        + (0xE0).to_bytes(2, "little") + bytes(2)
    section = b".rsrc".ljust(8, b"\0") + bytes(8) + len(body).to_bytes(4, "little") \
        + (0x400).to_bytes(4, "little") + bytes(16)
    return (bytes(dos) + header + bytes(0xE0) + section).ljust(0x400, b"\0") + body


CLIENT = pe(b"ISteamClient017", b"ISteamApps008")
STOCK_WRAPPER = pe(b"SteamAPI_ISteamClient_GetISteamApps", b"SteamAPI_ISteamApps_GetAppBuildId")


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "Steam"
        (self.root / "steamapps").mkdir(parents=True)
        patcher = mock.patch.dict(RUN, {"EXTRA_LIBRARIES": (), "SYSTEM_TOOLS": (), "STATE": str(self.tmp / "state.json")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.folder = self.tmp / "Game"
        self.folder.mkdir()
        (self.folder / "Game.exe").write_bytes(b"MZ")

    def write(self, relative, data):
        path = self.folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def target(self, start=None, kind="shortcut", appid="2150000000"):
        return RUN["Target"](appid, str(self.tmp / "compat"), str(self.folder), str(self.root), kind,
                             str(start) if start else None)

    def applied(self, env=None, start=None):
        target = self.target(start)
        state = RUN["steam_state"](target)
        result = {"WINEDLLOVERRIDES": env} if env is not None else {}
        RUN["prefer_game_steam_client"](result, state)
        return result, state


class SteamStateTest(Temp):
    def test_a_steam_settings_folder_is_an_emulator_and_its_steam_api_is_preferred(self):
        self.write("steam_settings/configs.main.ini", "[main]")
        self.write("steam_api64.dll", b"MZ")
        result, state = self.applied()
        self.assertTrue(state[2])
        self.assertIn("steam_api64", state[0])
        self.assertEqual(result["WINEDLLOVERRIDES"], "steam_api64=n,b;lsteamclient=d")

    def test_an_emulator_ini_and_api_dll_are_detected_in_a_bin_folder(self):
        self.write("bin/x64/steam_api.dll", b"MZ")
        self.write("bin/x64/steam_emu.ini", "[Steam]\n")
        result, _ = self.applied()
        self.assertEqual(result["WINEDLLOVERRIDES"], "steam_api=n,b;lsteamclient=d")

    def test_a_replacement_client_dll_is_detected_by_its_interfaces(self):
        self.write("steamclient64.dll", CLIENT)
        result, _ = self.applied()
        self.assertEqual(result["WINEDLLOVERRIDES"], "steamclient64=n,b;lsteamclient=d")

    def test_a_stock_steamworks_wrapper_alone_is_not_taken_for_an_emulator(self):
        self.write("steam_api64.dll", STOCK_WRAPPER)
        result, state = self.applied()
        self.assertFalse(state[2])
        self.assertNotIn("WINEDLLOVERRIDES", result)

    def test_an_own_app_id_beside_a_steam_wrapper_prefers_the_game_libraries(self):
        self.write("steam_appid.txt", "123")
        self.write("steam_api64.dll", STOCK_WRAPPER)
        result, _ = self.applied()
        self.assertEqual(result["WINEDLLOVERRIDES"], "steam_api64=n,b;lsteamclient=d")

    def test_caller_overrides_keep_their_setting_and_other_entries(self):
        self.write("steam_api64.dll", b"MZ")
        self.write("steam_settings/configs.main.ini", "[main]")
        result, _ = self.applied("dxgi=n;steam_api64=b;lsteamclient=n,b")
        self.assertEqual(result["WINEDLLOVERRIDES"], "dxgi=n;steam_api64=b;lsteamclient=n,b")

    def test_a_linked_folder_outside_the_game_is_not_scanned(self):
        other = self.tmp / "Other"
        other.mkdir()
        (other / "steam_api64.dll").write_bytes(b"MZ")
        (self.folder / "bin").symlink_to(other)
        _, state = self.applied()
        self.assertEqual(state, (set(), False, False))

    def test_a_steam_title_and_another_program_are_not_scanned(self):
        self.write("steam_api64.dll", b"MZ")
        self.write("steam_settings/configs.main.ini", "[main]")
        self.assertEqual(RUN["steam_state"](self.target(kind="steam")), (set(), False, False))
        self.assertEqual(RUN["steam_state"](self.target(kind="own")), (set(), False, False))

    def test_environment_leaves_steam_ids_unset_for_a_game_with_its_own_libraries(self):
        self.write("steam_api64.dll", CLIENT)
        env = RUN["environment"]({"SteamAppId": "999", "SteamGameId": "999", "SteamOverlayGameId": "999"},
                                 self.target(), "/tool", str(self.root))
        self.assertNotIn("SteamAppId", env)
        self.assertEqual(env["STEAM_COMPAT_APP_ID"], "0")
        self.assertNotIn("SteamGameId", env)


if __name__ == "__main__":
    unittest.main()
