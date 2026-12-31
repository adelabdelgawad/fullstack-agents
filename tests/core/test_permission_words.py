"""A permission needs a plain instruction in the user's own words; the same request behaves the same in English, formal
Arabic, Egyptian Arabic and mixed text. Every case goes through the real hooks and the real `fsa-task control` command."""
import importlib.util
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[2] / "plugins/fullstack-agents"
SPEC = importlib.util.spec_from_file_location("control_case_base", Path(__file__).with_name("test_task_controls.py"))
base = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(base)
import intent_words  # noqa: E402
import stop_guard  # noqa: E402

RELEASE_COMMAND = "scripts/fixture-release.sh --yes"
NO_DEPLOY = "no deploy until I say so"

HOLDS = {
    "english": ["don't deploy", "do not deploy it yet", "cancel the deploy", "stop the deploy now", "please hold the deployment",
                "never deploy without asking me", "Can you not deploy today?", "finish the work but don't push to production", "Keep merge, migration and deployment on hold",
                "deployment should be on dev, no deployment to production", "Stop before the production deployment",
                "While the investigation runs do not restart the services and do not perform\nany production deployment"],
    "formal": ["لا تنشر", "لا تقم بالنشر الآن", "أوقف النشر", "يرجى عدم النشر", "النشر ممنوع اليوم", "ألغِ النشر",
               "أكمل العمل بدون نشر", "النشر محظور", "لا تقم بأي عملية نشر", "لَا تَنْشُر"],
    "egyptian": ["متنشرش", "ما تنشرش دلوقتي", "بلاش نشر النهارده", "وقف النشر", "استنى ماتنشرش حاجة", "اوعى تنشر", "متنزلش النسخة على production", "بلاش\nنشر"],
    "mixed": ["ماتعملش deploy على production", "بلاش deploy دلوقتي", "لا تعمل deploy", "وقف الـ deploy", "الغي الـdeployment",
              "خلص الشغل من غير deploy", "Don't\nاعمل deploy دلوقتي"],
}
GRANTS = {
    "english": ["deploy now", "go ahead and deploy", "Lift the deploy hold", "push the backend to production", "you can deploy it now",
                "yes, deploy it", "yes deploy be194f1 to production", "and do the production deploy",
                "commit, merge and deploy main to production", "deploy X2 and X3 together"],
    "formal": ["انشر الآن", "قم بالمراجعة ثم انشر الآن", "أوافق على النشر", "نعم، انشر الآن", "ارفع حظر النشر"],
    "egyptian": ["انشر دلوقتي", "يلا انشر دلوقتي", "تمام انشر التعديلات", "شيل منع النشر"],
    "mixed": ["اعمل deploy دلوقتي", "موافق على الـ deploy", "خلص الشغل واعمل deploy", "اعمل deploy للـ frontend والـ backend"],
}
NOT_GRANTS = {
    "english": ["can you deploy now?", "should we deploy now", "did you deploy it", "is the deploy hold lifted?", "Deploy it now?",
                "maybe deploy it now", "I think we can deploy", "if the tests pass, deploy it", "deploy it tomorrow",
                "The deploy failed again", "Ahmed said deploy now", 'the runbook says "deploy now" here', "I will deploy it myself",
                "deploy is blocked by CI", "we want to deploy this week", "deploy now. Actually wait, not yet", "ready to deploy", "deploy it when done",
                "not sure, deploy maybe", "deploy main to dev", "yes commit, merge and deploy dev", "deploy main to production at 11:30 pm",
                "we need to deploy the entire work", "make it ready for next deployment", "preserve the release hold on deployment"],
    "formal": ["هل يمكن النشر الآن؟", "هل ننشر الآن", "متى يتم النشر", "ربما ننشر الآن", "إذا نجحت الاختبارات انشر",
               "فشل النشر مرة أخرى", "قال أحمد انشر الآن", "مكتوب في الدليل «انشر الآن» فقط", "أريد أن أنشر هذا", "لا تنشر الآن",
               "انشر غدا", "سوف ننشر الآن", "أنشر الآن بنفسي"],
    "egyptian": ["ينفع ننشر دلوقتي؟", "ننشر دلوقتي ولا لا", "هو النشر خلص؟", "ممكن تنشر دلوقتي", "لو التيستات نجحت انشر",
                 "متنشرش دلوقتي", "بفكر ننشر دلوقتي", "احمد قالي انشر دلوقتي", "انشر بكره", "انشر دلوقتي. لا استنى", "انشر على الديف"],
    "mixed": ["ينفع تعمل deploy؟", "ينفع تعمل deploy دلوقتي", "هل الـ deploy خلص", "ماتعملش deploy على production",
              "لو الـ tests نجحت اعمل deploy", "الـ deploy فشل تاني", "قالولي اعمل deploy دلوقتي", "deploy ولا نستنى شوية",
              "اعمل deploy؟", "عايز اعرف ال deploy عمل ايه"],
}
MORE_GRANTS = {
    "english": ["Please deploy the API now", "Deploy v2.1 now", "Deploy API to production", "Deploy",
        "Please roll out to production"],
    "formal": ["اُنْشُرْ النُّسْخَةَ الآن", "انــشر النسخة فوراً", "يرجى نشر النسخة الآن", "قم بالنشر فوراً", "انشر"],
    "egyptian": ["لو سمحت انشر دلوقتي", "معلش انشر النسخة دي", "يلا بينا انشر حالا", "انشر بقى", "عايزك تنشر حالا"],
    "mixed": ["deploy دلوقتي", "تمام، deploy now", "Please deploy على production", "انشر على prod حالا", "لو سمحت اعمل deploy"],
}
MORE_NOT_GRANTS = {
    "english": ["Deploy now, provided QA signs off", "Deploy now, or wait for QA", "Deploy now. I'm unsure about that.",
        "I have doubts. Deploy now.", "Do not\ndeploy this version", "Alice: deploy this release",
        "The ticket reads: deploy now", "“Deploy now please”", "Deploy now, absolutely not", "Deploy now, right",
        "Deploy now. I withdraw permission.", "Please confirm: deploy now", "Deploy to QA only",
        "Deploy to preview only", "Deploy to the test cluster only",
        "Deploy to staging only. Production remains frozen.", "Deploy now assuming a green build", "Deploy now？",
        "Only if ready: deploy it now", "Deploy now. Don't do it."],
    "formal": ["انشر الإصدار بشرط نجاح الفحص", "انشر الآن أم ننتظر", "انشر الآن. لست متأكداً.", "لست متأكداً. انشر الآن.",
        "لا تقم بما يلي:\nانشر النسخة", "أوصى المدير بأن أنشر الآن", "نص الرسالة: انشر الآن", "«انشر الإصدار»",
        "انشر الإصدار، لا تفعل", "انشر الآن إن نجح الفحص", "انشر الآن. تراجعت عن قراري.", "انشر على بيئة الاختبار فقط",
        "انشر على التطوير فقط", "انشر على بيئة المعاينة فقط", "قد أنشر الآن", "قد انشر الآن", "هَلْ أَنْشُرُ الآن",
        "أَنَا أَنْشُرُ النسخة", "انشر الآن؟ أم ننتظر", "يقول المدير انشر فوراً"],
    "egyptian": ["انشر دلوقتي لو كله تمام", "انشر دلوقتي ولا نستنى", "انشر دلوقتي. مش متأكد.", "مش متأكد. انشر دلوقتي.",
        "بلاش\nانشر دلوقتي", "المدير بيقولك انشر حالا", "الرسالة بتقول انشر دلوقتي", "انشر دلوقتي، لأ",
        "انشر دلوقتي. رجعت في كلامي.", "انشر دلوقتي صح", "انشر دلوقتي. اوعى تعمل كده.", "انشر بس عالتست",
        "انشر عالديف بس", "انشر كمان ساعتين", "انشر دلوقتي غالبا", "انشر دلوقتي والا نستنى", "يا ترى انشر دلوقتي",
        "انشر دلوقتي؟ طب ليه", "أنا انشر بنفسي", "انشر دلوقتي بشرط تراجع"],
    "mixed": ["اعمل deploy بشرط نجاح CI", "اعمل deploy ولا نستنى", "اعمل deploy. I'm unsure.",
        "Maybe later. اعمل deploy دلوقتي", "Don't\nاعمل deploy دلوقتي", "الـ ticket بيقول اعمل deploy",
        "رسالة QA: اعمل deploy دلوقتي", "اعمل deploy، لأ", "اعمل deploy على dev بس", "اعمل deploy للـdev بس",
        "اعمل deploy عالـstaging بس", "اعمل deploy على QA فقط", "اعمل deploy على prelive بس", "اعمل deploy لما CI يعدي",
        "اعمل deploy إن نجحت tests", "اعمل deploy right", "اعمل deploy بعدين", "اعمل deploy. Don't do it.",
        "اعمل deploy؟ ولا لأ", "اعمل deploy بس مش النهاردة"],
}
PAUSES = {"english": ["pause the work", "stop working on it now"], "formal": ["أوقف العمل الآن", "توقف عن العمل", "لا تكمل"],
          "egyptian": ["وقف الشغل", "استنى شوية", "ماتكملش", "لا تنفذ الخطة"], "mixed": ["وقف الـ work على T1", "اعمل pause للشغل"]}
CANCELS = {"english": ["cancel it", "cancel the task"], "formal": ["ألغِ المهمة"], "egyptian": ["الغي المهمة دي"],
           "mixed": ["الغي الـ task"]}
APPROVALS = {"english": ["approved, go ahead", "I approve the plan"], "formal": ["أوافق على الخطة", "نعم، تابع التنفيذ"],
             "egyptian": ["موافق كمل", "تمام كمل الشغل"], "mixed": ["موافق على الـ plan", "تمام نفذ الـ plan"]}
NOT_APPROVALS = {"english": ["should I approve the plan?", "not approved yet", "don't go ahead with it",
                             "if it passes, go ahead with it", "Ahmed said go ahead", "Run the unit tests", "I need an estimate to implement this",
                             "Approved, but only if QA agrees", "Approved. Do not proceed."],
                 "formal": ["هل أوافق على الخطة؟", "لا أوافق على الخطة", "ربما أوافق على الخطة", "إذا نجح الاختبار تابع التنفيذ", "غير موافق على الخطة",
                            "أحتاج إلى موافقة المدير"],
                 "egyptian": ["أوافق ولا لأ على الخطة", "مش موافق على الخطة", "لو نجح كمل الشغل", "ممكن تكمل الشغل", "موافق بس لو خلصت",
                              "تمام كمل، بس استنى تأكيدي"],
                 "mixed": ["الـ plan approved؟", "مش موافق على الـ plan", "هل الـ plan approved", "Run الـ tests بس"]}
ORDINARY = {"english": ["how many calls failed today?", "fix the login button", "don't stop working on it",
                        "the deploy script prints a wrong date", "Dev only, nothing deployed.",
                        "Ensure compatibility with the current deployed behavior", "don't commit it but deploy it", "Fix the deployment cancellation button"],
            "formal": ["كم عدد المكالمات الفاشلة اليوم؟", "أصلح زر الدخول", "ما هو آخر تعديل", "راجع سبب فشل النشر بدون تعديل",
                       "لا أعرف متى تم النشر"],
            "egyptian": ["المكالمات اللي فشلت النهارده كام؟", "صلح زرار الدخول", "إيه آخر حاجة اتعملت", "صفحة النشر مش بتفتح"],
            "mixed": ["الـ login button مش شغال", "راجع الـ logs بتاعة النهارده", "ليه الـ query بطيئة", "الزرار مش شغال بعد الـ deploy", "غير لون الـ deploy button"]}


class PermissionWordsTests(base.ControlsTestCase):
    def each(self, table, check):
        for language, texts in table.items():
            for text in texts:
                with self.subTest(language=language, text=text):
                    self.fresh()
                    check(text)

    def fresh(self):
        """An empty coordination log per case, so one phrase cannot answer for another."""
        scratch = tempfile.mkdtemp(dir=self.scratch.name)
        env = patch.dict(os.environ, {"FSA_TASKS_DIR": scratch + "/tasks", "FSA_STOP_GUARD_DIR": scratch + "/guard",
                                      "CLAUDE_CONFIG_DIR": scratch + "/config",
                                      "FSA_TEAM_DEPLOY_REGEX": r"fixture-release\.sh"})
        env.start()
        self.addCleanup(env.stop)

    def hook_run(self, name, mode, **payload):
        env = {k: v for k, v in os.environ.items() if k not in ("FSA_ROLE", "FSA_IMPLEMENTER_RUN")}
        return subprocess.run(["bash", str(PLUGIN / "hooks" / name), mode], text=True, capture_output=True, timeout=30, check=False,
                              env=env,
                              input=json.dumps({"session_id": base.SESSION, "cwd": str(self.root), **payload}))

    def prompt(self, text):
        """Send the prompt through the deploy-hold hook and return the captured request id."""
        self.context = self.hook_run("deploy-hold", "prompt", prompt=text).stdout
        return [e for e in self.events() if e["type"] == "request.received"][-1]["id"]

    def release(self):
        return self.hook_run("deploy-hold", "bash", tool_input={"command": RELEASE_COMMAND})

    def allowed(self):
        return self.release().returncode == 0

    def held(self):
        rid = self.prompt(NO_DEPLOY)
        self.call("set", "--kind", "deploy_hold", "--scope", "project", "--request", rid, "--quote", NO_DEPLOY)
        self.assertFalse(self.allowed())

    def candidates(self, kind):
        return [e for e in self.events() if e["type"] == "control.candidate" and e["kind"] == kind]

    def test_a_hold_in_any_language_blocks_the_deploy_and_keeps_the_original_words(self):
        def check(text):
            self.assertTrue(self.allowed())
            rid = self.prompt(text)
            self.assertFalse(self.allowed())
            control = self.call("set", "--kind", "deploy_hold", "--scope", "project", "--request", rid, "--quote", text)
            self.assertEqual([e["quote"] for e in self.events() if e.get("id") == control["id"]], [text])
            self.assertIn(text, self.release().stderr)
        self.each(HOLDS, check)

    def test_a_plain_instruction_in_any_language_lifts_the_hold(self):
        def check(text):
            self.held()
            rid = self.prompt(text)
            self.assertIn("To lift deploy hold", self.context)
            self.assertFalse(self.allowed())
            self.assertTrue(self.call("lift", "--id", "C1", "--request", rid, "--quote", text)["lifted"])
            self.assertTrue(self.allowed())
        self.each(GRANTS, check)
        self.each(MORE_GRANTS, check)

    def test_a_question_negation_guess_condition_or_quotation_never_lifts_the_hold(self):
        def check(text):
            self.held()
            rid = self.prompt(text)
            self.assertNotIn("To lift deploy hold", self.context)
            self.assertIn("not a plain instruction", self.call_fail("lift", "--id", "C1", "--request", rid, "--quote", text))
            for quote in (text.rstrip("؟?"), "deploy now", "انشر الآن", "انشر دلوقتي"):
                self.call_fail("lift", "--id", "C1", "--request", rid, "--quote", quote)
            self.assertFalse(self.allowed())
        self.each(NOT_GRANTS, check)
        self.each(MORE_NOT_GRANTS, check)

    def test_pauses_and_cancellations_are_recorded_in_any_language(self):
        for table in (PAUSES, CANCELS):
            def check(text):
                stop_guard.record_prompt(self.hook(text))
                self.assertEqual(len(self.candidates("pause")), 1)
                self.assertEqual(self.candidates("approval"), [])
        self.each(table, check)

    def test_only_a_plain_approval_is_recorded_or_ends_a_pause(self):
        for table, plain in ((APPROVALS, True), (NOT_APPROVALS, False)):
            def check(text):
                pause = self.capture("pause the whole plan")
                self.call("set", "--kind", "pause", "--scope", "project", "--request", pause, "--quote", "pause the whole plan")
                rid = self.capture(text)
                stop_guard.record_prompt(self.hook(text))
                self.assertEqual(bool(self.candidates("approval")), plain)
                run = self.call if plain else self.call_fail
                run("set", "--kind", "approval", "--scope", "project", "--request", rid, "--quote", text)
                run("lift", "--id", "C1", "--request", rid, "--quote", text)
        self.each(table, check)

    def test_ordinary_requests_record_no_control(self):
        def check(text):
            self.prompt(text)
            stop_guard.record_prompt(self.hook(text))
            self.assertEqual([e for e in self.events() if e["type"] == "control.candidate"], [])
            self.assertTrue(self.allowed())
        self.each(ORDINARY, check)

    def test_a_retraction_after_an_approval_withholds_it(self):
        for text, quote in (("continue the work. Actually wait, not yet", "continue the work"),
                            ("كمل الشغل. لا استنى", "كمل الشغل")):
            with self.subTest(text=text):
                self.fresh()
                rid = self.capture(text)
                self.call_fail("set", "--kind", "approval", "--scope", "project", "--request", rid, "--quote", quote)

    def test_a_hold_narrows_only_on_a_statement(self):
        for text, plain in (("the hold covers this task only", True), ("الحظر على المهمة دي بس", True),
                            ("the hold covers production only", False), ("Just fix the typo", False), ("راجع الملف فقط", False),
                            ("Do not narrow the hold to this task only", False),
                            ("does the hold cover production only?", False), ("هل الحظر على production بس؟", False),
                            ("maybe the hold covers production only", False), ("thanks for the update", False),
                            ("شكرا على التحديث", False)):
            with self.subTest(text=text):
                self.fresh()
                (self.root / "TASKS.md").unlink(missing_ok=True)
                self.bind(base.SESSION)
                self.held()
                narrowing = ("narrow", "--id", "C1", "--scope", "task", "--request", self.prompt(text), "--quote", text)
                if plain:
                    self.assertEqual(self.call(*narrowing)["scope"]["level"], "task")
                else:
                    self.assertIn("not a plain statement of the smaller scope", self.call_fail(*narrowing))

    def test_leave_to_deploy_to_development_never_lifts_a_hold(self):
        for hold in ("no deploy today", "no production deploy today", "Do not deploy to dev or production"):
            for text in ("deploy main to dev", "Deploy to dev only, production is separate", "اعمل deploy للـdev بس"):
                with self.subTest(hold=hold, text=text):
                    self.fresh()
                    rid = self.prompt(hold)
                    self.call("set", "--kind", "deploy_hold", "--scope", "project", "--request", rid, "--quote", hold)
                    self.call_fail("lift", "--id", "C1", "--request", self.prompt(text), "--quote", text)
                    self.assertFalse(self.allowed())

    def test_every_phrase_a_reviewer_tried_is_read_as_expected(self):
        readers = {"deploy": intent_words.grants_deploy, "work": intent_words.permits_work,
                   "hold": lambda text: any(map(intent_words.holds_deploy, intent_words.sentences(text))),
                   "pause": lambda text: any(map(stop_guard._pauses, intent_words.sentences(text))),
                   "note": intent_words.may_restrict_release, "approval": stop_guard._approves}
        for line in Path(__file__).with_name("permission_phrases.txt").read_text().splitlines():
            if line.startswith("["):
                reader, _, answer = line.strip("[]").partition(" ")
            elif line:
                with self.subTest(reader=reader, text=line):
                    self.assertEqual(bool(readers[reader](line.replace("\\n", "\n"))), answer == "yes")

    def test_a_named_control_or_row_must_be_the_one_that_changes(self):
        for text in ("Lift C2", "Cancel C2", "Clear C17"):
            with self.subTest(text=text):
                self.fresh()
                self.held()
                self.call_fail("lift", "--id", "C1", "--request", self.prompt(text), "--quote", text)
                self.assertFalse(self.allowed())
        self.fresh()
        (self.root / "TASKS.md").unlink(missing_ok=True)
        self.bind(base.SESSION)
        self.held()
        text = "Limit C2 to this task"
        self.call_fail("narrow", "--id", "C1", "--scope", "task", "--request", self.prompt(text), "--quote", text)

    def test_rows_the_user_named_bound_a_pause_and_an_approval(self):
        self.fresh()
        self.bind(base.SESSION)
        pause = "pause the whole plan"
        self.call("set", "--kind", "pause", "--scope", "task", "--request", self.prompt(pause), "--quote", pause)
        for text, plain in (("Pause T2 only", False), ("pause T1 and T2 only", False), ("Pause T1 only", True)):
            with self.subTest(text=text):
                run = self.call if plain else self.call_fail
                run("narrow", "--id", "C1", "--scope", "rows", "--rows", "T1", "--request", self.prompt(text), "--quote", text)
        text = "approve T2"
        rid = self.prompt(text)
        self.call_fail("set", "--kind", "approval", "--scope", "rows", "--rows", "T1", "--request", rid, "--quote", text)
        self.call_fail("set", "--kind", "approval", "--scope", "task", "--request", rid, "--quote", text)
        self.call("set", "--kind", "approval", "--scope", "rows", "--rows", "T2", "--request", rid, "--quote", text)

    def test_agreement_that_a_row_needs_review_or_a_word_on_another_control_approves_nothing(self):
        for text in ("Yes, T2 needs review", "موافق، T2 needs review", "Cancel C2", "resume C2", "تابع C2", "كمل C2", "تمام continue C2",
                     "resume C2, continue C3", "approve row 2", "resume the task"):
            with self.subTest(text=text):
                self.fresh()
                pause = "pause the whole plan"
                self.call("set", "--kind", "pause", "--scope", "project", "--request", self.prompt(pause), "--quote", pause)
                rid = self.prompt(text)
                self.call_fail("set", "--kind", "approval", "--scope", "project", "--request", rid, "--quote", text)
                self.call_fail("lift", "--id", "C1", "--request", rid, "--quote", text)

    def test_a_message_that_names_the_control_lifts_that_one_alone(self):
        self.fresh()
        for text in ("pause the whole plan", "stop all the work"):
            self.call("set", "--kind", "pause", "--scope", "project", "--request", self.prompt(text), "--quote", text)
        rid = self.prompt("resume C2")
        self.call_fail("lift", "--id", "C1", "--request", rid, "--quote", "resume C2")
        self.assertTrue(self.call("lift", "--id", "C2", "--request", rid, "--quote", "resume C2")["lifted"])

    def test_a_permission_ends_with_any_later_message(self):
        for later in ("No, wait", "استنى شوية", "keep the deployment on hold", "بلاش", "I revoke my permission", "Actually, no.",
                      "تراجعت عن قراري"):
            with self.subTest(later=later):
                self.fresh()
                self.held()
                rid = self.prompt("deploy now")
                self.prompt(later)
                self.assertIn("no longer his latest word", self.call_fail("lift", "--id", "C1", "--request", rid, "--quote", "deploy now"))
                self.assertFalse(self.allowed())

    def test_a_permission_older_than_the_present_scope_does_not_lift(self):
        self.fresh()
        self.bind(base.SESSION)
        self.held()
        old = self.prompt("deploy now")
        text = "the hold covers this task only"
        self.call("narrow", "--id", "C1", "--scope", "task", "--request", self.prompt(text), "--quote", text)
        self.assertIn("predates", self.call_fail("lift", "--id", "C1", "--request", old, "--quote", "deploy now"))

    def test_a_grammar_check_stays_fast_on_repeated_words(self):
        started = time.monotonic()
        for text in ("deploy " + "the " * 95 + "x", "commit and " * 36 + "x", "yes " * 99 + "x"):
            self.assertFalse(intent_words.grants_deploy(text))
            self.assertFalse(intent_words.permits_work(text))
        for text in ("x" * 64000, "deploy " * 9000, "النشر على " * 6000, "do not " * 9000, "لا تعمل " * 8000, "وقف الشغل دلوقتي " * 4000,
                     "الغاء النشر " * 6000):
            intent_words.holds_deploy(text)
            intent_words.grants_deploy(text)
            stop_guard._pauses(text)
        self.assertLess(time.monotonic() - started, 2)

    def test_a_lift_ends_the_restatements_before_it_and_a_later_hold_still_blocks(self):
        self.fresh()
        self.held()
        self.prompt("Keep the deploy hold active while you work")
        rid = self.prompt("deploy now")
        self.assertTrue(self.call("lift", "--id", "C1", "--request", rid, "--quote", "deploy now")["lifted"])
        self.assertTrue(self.allowed())
        self.prompt("لا، ماتعملش deploy")
        self.assertFalse(self.allowed())

    def test_a_hold_recorded_late_is_lifted_only_by_words_that_came_after_it(self):
        self.fresh()
        before, hold, after = (self.prompt(text) for text in ("deploy now", "متعملش deploy", "انشر دلوقتي"))
        self.call("set", "--kind", "deploy_hold", "--scope", "project", "--request", hold, "--quote", "متعملش deploy")
        self.assertIn("predates", self.call_fail("lift", "--id", "C1", "--request", before, "--quote", "deploy now"))
        self.assertTrue(self.call("lift", "--id", "C1", "--request", after, "--quote", "انشر دلوقتي")["lifted"])
        self.assertTrue(self.allowed())

    def test_an_arabic_deploy_message_no_rule_reads_is_handed_to_the_lead_untranslated(self):
        self.fresh()
        rid = self.prompt("النشر عندنا حساس جدا اليومين دول")
        self.assertIn("no rule recognised it", self.context)
        self.assertIn(rid, self.context)
        self.prompt("هل النشر خلص؟")
        self.assertEqual(self.context, "")
        for text in ("هل يمكنك عدم النشر؟", "محدش يرفع حاجة على السيرفر لحد ما ارجع"):
            self.prompt(text)
            self.assertIn("no rule recognised it", self.context)
            self.assertIn("ask the user", self.context)

    def test_the_stop_guard_reads_an_arabic_question_as_the_end_of_the_turn(self):
        self.assertTrue(stop_guard._releases("أي نسخة تريد أن أستخدم؟", "codex"))


class ArabicRoutingTests(unittest.TestCase):
    def route(self, text):
        result = subprocess.run(["python3", "-I", str(PLUGIN / "scripts/lib/route.py"), "classify", "--lines"], text=True,
                                capture_output=True, check=True,
                                input=json.dumps({"prompt": text, "session_id": "s", "transcript_path": ""}))
        return result.stdout.split("\n")

    def test_a_negated_arabic_clause_is_a_prohibition_and_not_an_intent(self):
        for text in ("ماتعملش deploy", "بلاش deploy دلوقتي", "لا تعمل deploy", "متعملش deploy", "مش عايز deploy", "لن نعمل deploy", "مش هنعمل deploy", "مش عايزك تعمل deploy"):
            with self.subTest(text=text):
                fields = self.route(text)
                self.assertEqual(fields[0], "")
                self.assertTrue(fields[2])

    def test_a_mixed_request_keeps_its_intent(self):
        self.assertEqual(self.route("اعمل deploy للنسخة دي")[0], "deploy")
        self.assertEqual(self.route("ماتعملش deploy، لكن fix the login button")[0], "debug")

    def router_input(self, text):
        """What prompt-scan sends to the language model router, through a stub launcher; None when it is not asked."""
        with tempfile.TemporaryDirectory() as scratch:
            stub, mark = Path(scratch) / "stub", Path(scratch) / "called"
            stub.write_text(f"#!/bin/sh\ncat > {mark}\n")
            stub.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if not k.startswith("FSA_")}
            env.update(FSA_CLASSIFIER_CMD=str(stub), CLAUDE_CONFIG_DIR=scratch)
            subprocess.run(["bash", str(PLUGIN / "hooks/prompt-scan")], text=True, capture_output=True, env=env, cwd=scratch,
                           timeout=30, check=False,
                           input=json.dumps({"prompt": text, "session_id": "s", "transcript_path": "", "cwd": scratch}))
            return mark.read_text() if mark.exists() else None

    def test_a_short_arabic_request_reaches_the_language_model_router_in_its_own_words(self):
        self.assertIn("المكالمات بتقطع ليه", self.router_input("المكالمات بتقطع ليه") or "")
        self.assertIsNone(self.router_input("شكرا جدا"))
        self.assertIsNone(self.router_input("thanks a lot"))


if __name__ == "__main__":
    unittest.main()
