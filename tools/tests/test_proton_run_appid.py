import os
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest import mock


BIN = Path(__file__).resolve().parents[1] / "linuxfs/overlay/usr/local/bin"
RUN = runpy.run_path(str(BIN / "droiddeck-proton-run"))["main"].__globals__


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "Steam"
        (self.root / "steamapps").mkdir(parents=True)
        patcher = mock.patch.dict(RUN, {"EXTRA_LIBRARIES": (), "SYSTEM_TOOLS": (), "STATE": str(self.tmp / "state.json")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, relative, data, mode=0o644):
        path = self.tmp / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        path.chmod(mode)
        return path

    def target(self, install, start=None, appid="2150000000", kind="shortcut"):
        return RUN["Target"](appid, str(self.tmp / "compat"), str(install), str(self.root), kind,
                             str(start) if start else None)


class OwnSteamIdTest(Temp):
    def game(self, app_id="123"):
        folder = self.tmp / "Game"
        folder.mkdir()
        (folder / "Game.exe").write_bytes(b"MZ")
        if app_id is not None:
            self.write("Game/steam_appid.txt", app_id)
        return folder

    def test_an_app_id_beside_the_exe_counts(self):
        self.assertTrue(RUN["own_steam_id"](self.target(self.game())))

    def test_a_steam_settings_app_id_counts(self):
        folder = self.game(app_id=None)
        self.write("Game/steam_settings/steam_appid.txt", "123")
        self.assertTrue(RUN["own_steam_id"](self.target(folder)))

    def test_an_app_id_between_the_exe_and_the_start_folder_counts(self):
        folder = self.tmp / "Game"
        (folder / "bin").mkdir(parents=True)
        (folder / "bin/Game.exe").write_bytes(b"MZ")
        self.write("Game/bin/steam_appid.txt", "123")
        self.assertTrue(RUN["own_steam_id"](self.target(folder / "bin", folder)))

    def test_a_sibling_games_app_id_does_not_count(self):
        start = self.tmp / "Shelf"
        folder = start / "A"
        folder.mkdir(parents=True)
        (folder / "A.exe").write_bytes(b"MZ")
        self.write("Shelf/B/steam_appid.txt", "456")
        self.assertFalse(RUN["own_steam_id"](self.target(folder, start)))

    def test_a_zero_app_id_does_not_count(self):
        self.assertFalse(RUN["own_steam_id"](self.target(self.game("0"))))

    def test_spacewar_does_not_count(self):
        self.assertFalse(RUN["own_steam_id"](self.target(self.game("480"))))

    def test_a_non_numeric_app_id_does_not_count(self):
        self.assertFalse(RUN["own_steam_id"](self.target(self.game("123abc"))))

    def test_a_non_ascii_digit_app_id_does_not_count(self):
        self.assertFalse(RUN["own_steam_id"](self.target(self.game("\u00b2"))))

    def test_a_plain_game_has_no_app_id(self):
        self.assertFalse(RUN["own_steam_id"](self.target(self.game(None))))

    def test_a_non_regular_app_id_is_not_opened(self):
        folder = self.game(app_id=None)
        os.mkfifo(str(folder / "steam_appid.txt"))
        with mock.patch("builtins.open", side_effect=AssertionError("opened a non-regular file")):
            self.assertFalse(RUN["own_steam_id"](self.target(folder)))


class EnvironmentTest(Temp):
    def game(self):
        folder = self.tmp / "Game"
        folder.mkdir()
        (folder / "Game.exe").write_bytes(b"MZ")
        return folder

    def inherited(self):
        return {"SteamAppId": "999", "SteamGameId": "999", "SteamOverlayGameId": "999", "STEAM_COMPAT_APP_ID": "999"}

    def test_own_app_id_removes_inherited_steam_ids(self):
        folder = self.game()
        self.write("Game/steam_appid.txt", "123")
        source = self.inherited()
        env = RUN["environment"](source, self.target(folder), "/tool", str(self.root))
        for name in ("SteamAppId", "SteamGameId", "SteamOverlayGameId"):
            self.assertNotIn(name, env)
        self.assertEqual(env["STEAM_COMPAT_APP_ID"], "0")
        self.assertEqual(source["SteamAppId"], "999")

    def test_a_plain_shortcut_keeps_the_plain_environment(self):
        appid = "2150000000"
        env = RUN["environment"](self.inherited(), self.target(self.game(), appid=appid), "/tool", str(self.root))
        game = str(int(appid) << 32 | 0x02000000)
        self.assertEqual((env["SteamAppId"], env["STEAM_COMPAT_APP_ID"]), ("0", "0"))
        self.assertEqual((env["SteamGameId"], env["SteamOverlayGameId"]), (game, game))

    def test_a_plain_shortcut_beside_another_games_app_id_keeps_the_plain_environment(self):
        start = self.tmp / "Shelf"
        folder = start / "A"
        folder.mkdir(parents=True)
        (folder / "A.exe").write_bytes(b"MZ")
        self.write("Shelf/B/steam_appid.txt", "456")
        env = RUN["environment"](self.inherited(), self.target(folder, start), "/tool", str(self.root))
        self.assertEqual(env["SteamAppId"], "0")
        self.assertIn("SteamGameId", env)

    def test_a_steam_title_keeps_its_own_ids(self):
        env = RUN["environment"](self.inherited(), self.target(self.game(), appid="480", kind="steam"),
                                 "/tool", str(self.root))
        self.assertEqual((env["SteamAppId"], env["SteamGameId"], env["SteamOverlayGameId"]), ("480", "480", "480"))

    def test_a_non_shortcut_program_keeps_the_old_environment(self):
        folder = self.game()
        self.write("Game/steam_appid.txt", "123")
        env = RUN["environment"](self.inherited(), self.target(folder, kind="own"),
                                 "/tool", str(self.root))
        self.assertEqual(env["SteamAppId"], "0")
        self.assertIn("SteamGameId", env)

    def test_an_explicit_game_id_still_wins(self):
        folder = self.game()
        self.write("Game/steam_appid.txt", "123")
        env = RUN["environment"](self.inherited(), self.target(folder), "/tool", str(self.root),
                                 game_id="777")
        self.assertNotIn("SteamAppId", env)
        self.assertEqual((env["SteamGameId"], env["SteamOverlayGameId"]), ("777", "777"))


if __name__ == "__main__":
    unittest.main()
