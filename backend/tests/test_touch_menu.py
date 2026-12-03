"""Offline coverage for the menu's trust gates and the shared touch flow."""

from unittest.mock import patch

from test_greeting_regenerate import _Base

# --- TUNABLES ---------------------------------------------------------------
TRUST_BOUNDARIES = (
    ("hair_ruffle", 60), ("cheek_pinch", 80), ("lean_in", 85),
    ("hug", 99), ("jaw_trace", 110),
)
MENU_HOLD_MS = 2500
# ---------------------------------------------------------------------------


class TouchMenuTests(_Base):
    def setUp(self):
        super().setUp()
        self.touch = self.api.touch_reactions
        self.menu = self.api.touch_menu
        self.addCleanup(self.touch._generation.shutdown, wait=True, cancel_futures=True)

    @staticmethod
    def gesture(spot, **changes):
        return {"spot": spot, "count": 1, "elapsed_ms": 0, **changes}

    def payload(self, *bursts, mode="natural"):
        return {"bursts": list(bursts), "mode": mode,
                "after_user_id": self.memory.latest_user_message_id(self.tab_a)}

    def post_touch(self, *bursts, **options):
        return self.client.post(f"/conversations/{self.tab_a}/touch", json=self.payload(*bursts, **options))

    def generated(self, _conv, read_event, _deadline, _retries):
        _, event = read_event()
        self.prompt_event = event
        return self.chat.AmadeusPack(assistant_reply_JPS="そうね。", assistant_reply_ENG="I see."), event

    def test_catalog_actions_and_stats_metadata(self):
        catalog = self.client.get("/stats").json["touch_menu"]
        self.assertEqual(catalog["hidden_trust"], 110)
        self.assertEqual(catalog["items"].keys(), self.menu.MENU_ITEMS.keys())
        for key, item in self.menu.MENU_ITEMS.items():
            with self.subTest(key=key):
                self.assertTrue(item.quick_action.strip())
                self.assertTrue(item.hold_action.strip())
                self.assertEqual(catalog["items"][key]["min_trust"], item.min_trust)
                self.assertEqual(self.touch._action(self.touch.Burst(f"menu:{key}", 1, 0, None)),
                                 item.quick_action)
                self.assertEqual(self.touch._action(self.touch.Burst(f"menu:{key}", 1, 0, None, MENU_HOLD_MS)),
                                 f"{item.hold_action} for 2.5 seconds")

    def test_trust_boundaries(self):
        with patch.object(self.chat, "generate_touch_pack", side_effect=self.generated):
            for item, minimum in TRUST_BOUNDARIES:
                for trust, status in ((minimum - 1, 400), (minimum, 200)):
                    with self.subTest(item=item, trust=trust):
                        self.touch.stats.set_stat("trust", trust)
                        res = self.post_touch(self.gesture(f"menu:{item}"))
                        self.assertEqual(res.status_code, status)
                        if status == 400:
                            self.assertEqual(res.json, {"message": "Unknown touch spot"})

    def test_pre_recorded_rejects_menu_ids_even_after_a_recorded_spot(self):
        self.touch.save_mode("pre-recorded")
        menu = self.gesture("menu:tie")
        for bursts in ((menu,), (self.gesture("head"), menu)):
            with self.subTest(bursts=bursts):
                res = self.post_touch(*bursts, mode="pre-recorded")
                self.assertEqual(res.status_code, 400)
                self.assertEqual(res.json, {"message": "No recorded line for this spot"})

    def test_bounds_and_namespace(self):
        for value in (0, self.touch.MAX_HOLD_MS + 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.touch.validate_burst(self.payload(self.gesture("menu:tie", hold_ms=value)))
        for value in (1, self.touch.MAX_HOLD_MS):
            with self.subTest(value=value):
                request = self.touch.validate_burst(self.payload(self.gesture("menu:tie", hold_ms=value)))
                self.assertEqual(request.bursts[0].hold_ms, value)
        for unknown in ("tie", "menu:head"):
            with self.subTest(unknown=unknown), self.assertRaises(ValueError):
                self.touch.validate_burst(self.payload(self.gesture(unknown)))

    def test_mixed_burst_prompt_confirmation_and_saved_detail(self):
        with patch.object(self.chat, "generate_touch_pack", side_effect=self.generated) as generate:
            res = self.post_touch(self.gesture("menu:tie"), self.gesture("left_breast"),
                                  self.gesture("menu:sleeve", hold_ms=MENU_HOLD_MS))
        self.assertEqual(res.status_code, 200)
        self.assertEqual([burst["spot"] for burst in res.json["touch_detail"]],
                         ["menu:tie", "chest", "menu:sleeve"])
        # The prompt has each action even when an adjacent screen spot resolves to chest.
        # Read it from the saved compact event as well as from the generator input.
        generate.assert_called_once()
        history = self.memory.build_prompt_messages(conversation_id=self.tab_a)
        for phrase in ("straightened your tie", "touched your chest", "held on to your sleeve for 2.5 seconds"):
            self.assertIn(phrase, self.prompt_event)
            self.assertIn(phrase, str(history))

    def test_failed_menu_touch_retries_the_saved_hold(self):
        path = f"/conversations/{self.tab_a}/touch-outcomes"
        self.touch.stats.set_stat("trust", 60)
        with patch.object(self.chat, "generate_touch_pack", side_effect=RuntimeError("test failure")):
            res = self.post_touch(self.gesture("menu:hair_ruffle", hold_ms=MENU_HOLD_MS))
        self.assertEqual(res.status_code, 502)
        history = self.client.post("/getMemory", json={"conversation_id": self.tab_a}).json
        outcome, = history["touch_outcomes"]
        self.assertEqual(outcome["detail"], [{"spot": "menu:hair_ruffle", "count": 1, "hold_ms": MENU_HOLD_MS}])
        retry_path = f"{path}/{outcome['id']}"
        self.touch.stats.set_stat("trust", 59)
        self.assertIn(b'"message": "Unknown touch spot"', self.client.post(retry_path).get_data())
        self.touch.stats.set_stat("trust", 60)
        self.touch.save_mode("pre-recorded")
        self.assertIn(b'"message": "No recorded line for this spot"', self.client.post(retry_path).get_data())
        self.touch.save_mode("natural")
        with patch.object(self.chat, "generate_touch_pack", side_effect=self.generated):
            retry = self.client.post(retry_path)
            body = retry.get_data()
        self.assertIn(b'"phase": "reply"', body)
        self.assertIn(b'"spot": "menu:hair_ruffle"', body)
        self.assertIn(b'"hold_ms": 2500', body)
        history = self.client.post("/getMemory", json={"conversation_id": self.tab_a}).json
        self.assertEqual(history["touch_outcomes"], [])
