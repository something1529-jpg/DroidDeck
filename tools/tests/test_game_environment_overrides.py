from pathlib import Path
import runpy
import unittest


MODULE = runpy.run_path(str(Path(__file__).resolve().parents[1] / "linuxfs/overlay/usr/local/bin/droiddeck-game-env"))


class GameEnvironmentOverridesTest(unittest.TestCase):
    def test_stored_overrides_keep_the_launcher_merge_and_the_stored_word(self):
        env = {"WINEDLLOVERRIDES": "steam_api64=n,b;lsteamclient=d"}
        config = {"version": 1, "shared": {"WINEDLLOVERRIDES": "dxgi=n"},
                  "games": {"42": {"WINEDLLOVERRIDES": "steam_api64=b"}}}
        result = MODULE["apply_config"](env, config, "42")
        self.assertEqual(result["WINEDLLOVERRIDES"], "steam_api64=b;lsteamclient=d;dxgi=n")

    def test_empty_stored_overrides_clear_the_launcher_ones(self):
        env = {"WINEDLLOVERRIDES": "steam_api64=n,b;lsteamclient=d"}
        result = MODULE["apply_config"](env, {"version": 1, "shared": {"WINEDLLOVERRIDES": ""}}, "42")
        self.assertEqual(result["WINEDLLOVERRIDES"], "")

    def test_empty_per_game_overrides_clear_the_shared_ones(self):
        config = {"version": 1, "shared": {"WINEDLLOVERRIDES": "foo=d"},
                  "games": {"42": {"WINEDLLOVERRIDES": ""}}}
        result = MODULE["apply_config"]({"WINEDLLOVERRIDES": "dxgi=n"}, config, "42")
        self.assertEqual(result["WINEDLLOVERRIDES"], "")


if __name__ == "__main__":
    unittest.main()
