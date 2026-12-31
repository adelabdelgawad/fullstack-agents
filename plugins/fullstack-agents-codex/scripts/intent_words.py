"""What the user's own words permit or restrict, in English, Arabic or both.

A permission is read by a closed grammar: the whole message must consist of the plain words below, so a question, negation,
condition, guess, report, quotation or any word the lists do not know is never permission, in any language. Restrictions are
read by open patterns instead: they only withhold a permission or flag a hold for the lead."""
import re
import unicodedata

ARABIC = re.compile("[\u0600-\u06ff]")
_MARKS = re.compile("[\u064b-\u065f\u0670\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "’": "'", "‘": "'"})
_SPLIT = re.compile(r"(?<=[.!?؟;؛])(?=\s|$)|\n")
_WRAPPED = re.compile(r"(?<=[^\s.!?؟;؛:])[ \t]*\n[ \t]*(?=[^\s\-*#>|\d])")
_WRAP_WIDTH = 60
_UNFINISHED = re.compile(r"(?:\b(?:not|dont|no|never|without|to|the|a|an|and|or|لا|ما|بلاش|عدم|بدون|غير|اوعى|على|في|ثم|و)|n['’]t|,|،)$", re.I)

# ---- questions
_ASKS = re.compile(
    r"^\W*(?:did|does|do (?:we|you|i|they)|is|are|was|were|why|what|how|can|could|should|shall|will|would|may|has|have|which"
    r"|where|who|when (?:do|does|will|can|should|is|are))\b"
    r"|\b(?:should|shall|can|could|may|do|must) (?:we|i)\b"
    r"|\b[وف]?(?:هل|ليه|لماذا|ازاي|كيف|امتي|متي|ينفع|ممكن|يمكن|ولا لا|يا تري|تقدر|نقدر|رايك|المفروض|ايه|ماذا)\b")

# ---- negation and restriction
_NO_DOUBT = re.compile(
    r"^\W*(?:no|nope|ok|okay|yes|yeah|لا|لاا|ايوه|ايوا|اه|نعم|تمام|طيب|ماشي|خلاص|يلا)\s*[,،]\s*"
    r"|\bno (?:problem|objection)s?\b|\b(?:مفيش|مافيش|لا|ما فيش) (?:مشكله|مانع|اعتراض)\b")
_VERB_SH = r"\bم(?:ا\s?)?(?:[تينه]\w{2,}|\w{3,}ت\w{0,3})ش\b"          # Egyptian negation: ma-VERB-sh
_NOT_EN = (r"\b(?:do not|dont|cannot|cant|wont|no|not|never|without|avoid|skip|hold|nothing|none|nor)\b|n't\b")
_DENIES = re.compile(r"\b(?:no|not|dont|never|until|لا|لن|مش|ما)\s|n't\s")
_STOP_EN = r"\b(?:cancel\w*|stop\w*|halt\w*|postpone\w*|delay\w*|pause\w*|block\w*|freeze|frozen|suspend\w*|wait)\b"
_BEFORE = re.compile("|".join((_NOT_EN, _STOP_EN)))
_FORBIDDING_AR = re.compile(r"\b[وف]?(?:لا(?!\s*[,،])|بلاش|اوعي|اوعوا|اياك|ممنوع|عدم|بدون|دون|من غير|لن|مش (?:عايز|عاوز|عايزين|عاوزين|لازم|ه\w+)|مش (?:عايز|عاوز)\w{1,2})\b|\b[وف]?م(?:ا\s?)?ت\w{2,}ش\b")
_POLITE_STOP = re.compile(
    r"^\W*(?:please )?(?:do not|don't(?! (?:you|we|i)\b)|dont|never|no)\b"
    r"|^\W*(?:can|could|would|will) (?:you|we) (?:please )?(?:not|hold|stop|pause|avoid|cancel|postpone|delay|wait)\b"
    r"|^\W*(?:ممكن |ينفع |لو سمحت |من فضلك )?(?:لا ت\w+|بلاش|اوعي|(?!م(?:ا\s?)?ينفع)" + _VERB_SH.replace(r"\b", "", 1) +
    r"|[تن]?وقف\w{0,3}|[تن]?لغي\w{0,3}|[تن]?اجل\w{0,3})")

# ---- deploying
_PROD = r"(?:prod(?:uction)?\b|live\b|(?:ال)?(?:برودكشن|بروداكشن|انتاج)\b)"
_SHIP = r"(?:push|ship|release|roll ?out|نزل\w{0,2}|ارفع\w{0,2}|ترفع\w{0,2}|تنزل\w{0,2}|\w{0,3}(?:رفع|نزل|طلع|طلق)\w{0,4})"
_DEPLOY = re.compile(r"deploy\w*|\bproduction release\b|\bgo(?:ing)? live\b|نشر|دي?بلوي"
                     r"|\b" + _SHIP + r"\b[^,،;؛]{0,40}?\b" + _PROD)
_HELD = re.compile(r"\bun-?deploy|deploy\w{0,8} (?:(?:it|them|this|is|are|must|should|has|have|been|be|on) ){0,2}"
                   r"(?:on hold|wait|never|forbidden|prohibited|blocked|paused|frozen|cancell?ed|postponed|stopped|later|tomorrow"
                   r"|not (?:allowed|yet|now|today|permitted|approved|until)|only (?:after|when|if|once|with) (?:i|my|permission|approval|explicit))\b"
                   r"|\bonly deploy\w* (?:after|when|if|once|with)\b|deploy\w*\b[^.;]{0,80}\bon hold\b"
                   r"|\b(?:keep|preserve|maintain|leave)\b[^.;]{0,80}\b(?:hold|freeze|ban|blocked)\b")
_NO_SHIP = re.compile(r"(?:\b(?:do not|don't|dont|never)|(?:^|[.!,;:]|\b(?:and|then|but|please))\W*(?:hold|postpone|delay|stop|cancel|pause|freeze)|(?:\bم(?:ا\s?)?تعمل\w{0,3}ش|\b(?:بلاش|بدون|من غير|لا تعمل)))\s+(?:the |any |this |اي |ال ?)?(?:ship(?:ping)?|release|roll ?out)"
                      r"(?:\s+(?:yet|now|today|it|this|anything|please|for|دلوقتي|الان|النهارده|اليوم|خالص|until\b.*))*\W*$")
# "deployed" that only describes the running version or reports a fact restricts nothing.
_DEPLOYED = re.compile(r"\b(?:nothing (?:(?:has|have) been |was |is |got )?|the |current(?:ly)? |missing |already )deployed\b")
# An Arabic negation or stop word forbids a deploy only when words of doing stand between them: "do not change the deploy
# settings" forbids something else.
_DOING = (r"(?:\s+ب?(?:ت|ي|ن|ال?)?(?:عمل|قوم|قم|قيام|نفذ|بدا|جري|تم)(?:وا|ي)?|\s+(?:ب ?)?(?:اي|كل|قبل|عن|ما|عمليه|عمليات|حاجه|موافقتي|اذني|ال|the|any|a)){0,3}?\s+")
_NAMED = r"(?:(?:و|ب|ل|لل)?(?:ال)?(?:deploy(?:ment|ing)?|نشر|دي?بلوي)\b|ه?[تني]نشر\w{0,2}\b)"
_STOPPING = r"(?:الغاء|ايقاف|وقف|حظر|منع|تعليق|تاجيل|تجميد)"
_STOPS = (r"(?:" + _STOPPING + r"|ن?وقف\w{0,3}|اوقف\w{0,3}|توقف\w{0,3}|ي(?:منع|حظر)|امتنع\w{0,2}|علق|امنع|ارجئ|[نت]?ا?جل\w{0,3}|[نت]?لغي|الغ(?:ي|وا|ها|ي?ه)?|استن[يو]\w{0,2}|انتظر\w{0,2})")
# A stop word instructs only where a clause starts; elsewhere it names something: "fix the stop problem".
_CLAUSE = (r"(?:^|[.!,،؛:\n]|\b[وف]?(?:يرجي|برجاء|رجاء|ارجو|لازم|يجب|مطلوب|المطلوب|لو سمحت|من فضلك|يا ريت|ممكن|ينفع|عايزك?|عاوزك?|عايزين|اريدك? ان|قرر\w{0,3}|طيب|خلاص|تمام"
           r"|يلا|اه|نعم|لا(?=\s*[,،])|ثم|بعدين|بعد كده|بس|لكن|دلوقتي|الان|and|then|but|please)\b|\bو)\W*")
_STOP_DEPLOY = _STOP_EN + r" (?:the |a |any |ال ?)?(?:production )?deploy\w*"
# "Don't change the deploy settings" and "add a cancel deployment button" speak about the product.
_LABEL = re.compile(
    r"\b(?:ال ?)?(?:زر|زرار|زراير|ازرار|صفحه|رساله|رسايل|رسائل|ايقونه|خيار|اعدادات|سجل|كلمه|نص|عنوان|شاشه|قايمه|قائمه)\s+(?:ال ?)?(?:" + _STOP_DEPLOY +
    "|(?:" + _STOPPING + r"\s+)?(?:ال ?)?(?:deploy(?:ment)?|نشر|دي?بلوي)\b)"
    r"|(?:\b(?:the|a|an|this)\s+|\b(?:ال|ل) ?)" + _STOP_DEPLOY + "|" + _STOP_DEPLOY + r"(?= (?:button|dialog|icon|page|toggle|modal|menu|label|text|message|test|settings?|endpoint|api|feature|option)\b)"
    r"|\b(?:chang|edit|modify|renam|delet|remov|touch|alter|updat)\w{0,3} (?:the |any |our )?deploy\w{0,5} (?:settings?|config\w{0,9}|button|page|script|label|logs?|files?|docs?)\b")
_EDITS = re.compile(
    r"((?:^|[.!,،؛;:\n]|\b(?:and|then|but|please|ثم|بس|لكن)\b)\W*(?:add|fix|show|hide|log|change|rename|update|translate|style|move|delete|remove|test|review|document|explain|create|improve|implement|build|support|handle|enable|allow"
    r"|اضف|ضيف|اصلح|صلح|غير|عدل|اعرض|احذف|امسح|شيل|راجع|شوف|اختبر|حسن|ترجم)\b(?:(?!\b(?:and|then|but|ثم|بس|لكن)\b)[^.!,،؛;:\n]){0,80}?)" + _STOP_DEPLOY)
# Every way of naming a release or a live system, by root; only for asking the lead to read the message.
_RELEASE = re.compile(r"deploy|\b(?:releas\w*|roll(?:ing|ed)? ?(?:out|back)|ship\w*|publish\w*|go(?:es|ing)? ?live|prod|production|live|servers?|hot ?fix\w*)\b"
                      r"|نشر|منشور|دي?بلوي|اصدار|ريل[يا]?[زس]|رو?ول ?(?:اوت|باك)|برود[كا]|بروداك|انتاج|لايف|سيرفر|سرفر|خادم|خوادم|هوت ?فيكس|اون ?لاين|\bonline\b"
                      r"|رفا?ع|نز[يا]?ل|طلا?[عق]")
_VERSION = re.compile(r"\b(?:push\w*|merg\w*|versions?|updates?|clients?|customers?|users?|env(?:ironment)?s?|main|master)\b"
                      r"|نسخ|تحديث|يحدث|تحدث|عميل|عملاء|مستخدم|بيي?ئه|ماستر|الفرع الرييسي|الفرع الرئيسي|بوش")
_KEEP = re.compile(r"\b(?:سيب\w*|خل[يو]\w*|ابقوا?|ابقي|اترك\w*|دعوا?|محدش|ماحدش|لا احد|ممنوع|مؤجل\w*|موجل\w*)\b")
_LIFTING = re.compile(r"\b(?:lift|remove|cancel|drop|clear|end|release(?= (?:the|this|that|our))|شيل|ارفع|الغ|الغي|ازل|فك|انه) (?:the |this |that |our |ال ?)?(?:(?:production|deploy|deployment|release) )*(?:hold|freeze|ban|حظر|هولد)\b")
_ENDS = r"(?!\s+(?:button|page|script|config\w*|settings?|logs?|record|status|message)\b)"
_FORBIDS_AR = re.compile(
    _CLAUSE + _STOPS + _DOING + "(?:ب ?)?" + _NAMED + _ENDS +
    r"|\b[وف]?(?:لا|لن|بلاش|اوعي|اوعوا|اياك|ممنوع|محظور|عدم|بدون|دون|من غير|م(?:ا ?)?فيش|لا (?:اريد|نريد|اسمح|نسمح|داعي|يوجد|يتم|يمكن|ينفع|يصح|يجوز|ينبغي)|م(?:ا ?)?(?:ينفع|يصح)ش|مش (?:ممكن|ه?ينفع)|مش (?:عايز|عاوز|عايزين|عاوزين|ه\w+|وقت|لازم|مسموح)|مش(?= ?ه?[تني])|مش (?:عايز|عاوز)\w{1,2}"
    r"|م(?:ا\s?)?ت(?:عمل|قوم|نفذ|بدا)\w{0,3}ش)" + _DOING + r"(?:ب ?)?" + _NAMED + _ENDS +
    r"|\b[وف]?م(?:ا\s?)?[تني]?نشر\w{0,3}ش\b"
    r"|\b(?:لا\s+|بلاش\s+|م(?:ا\s?)?)\w{0,3}(?:رفع|نزل|طلع|طلق|push|ship|release)\w{0,4}\b[^،,;؛]{0,40}?\b" + _PROD +
    r"|\b(?:ال ?)?(?:deploy(?:ment)?|نشر|دي?بلوي)\s+(?:(?:علي|ل|هذا|ده|\S*prod\S*|\S*انتاج|دلوقتي|لسه)\s+){0,2}(?:ممنوع|محظور|موقوف|متوقف|واقف|معلقا?"
    r"|ملغي|مرفوض|مؤجل|ل?بعدين|ل?بكره|غدا|لاحقا|يستني|يتاجل|مش (?:دلوقتي|الان|النهارده|مسموح)|لا(?!\s+[يت]))\b")


def unmark(text):
    """The text without vowel, direction and stretching marks."""
    return _MARKS.sub("", unicodedata.normalize("NFKC", text))


def fold(text):
    """Lower case, one spelling per Arabic letter and no vowel or direction marks; for matching only, never for storing."""
    text = unmark(text).translate(_LETTERS).lower()
    return " ".join(text.split(" ")).replace("الـ", "ال")


def stem(word):
    """The consonants of an Arabic word, so that singular and plural (رسالة, الرسايل) compare equal; "" when too few remain."""
    word = re.sub(r"^[وف]?(?:بال|كال|ال|لل)(?=\w{3})", "", re.sub(r"\W", "", fold(word)))
    word = re.sub(r"(?<=\w{3})(?:ات|ين|ون|ها|هم|ه)$", "", word)
    root = re.sub("[اويءئؤ]", "", word)
    return root if ARABIC.search(root) and len(root) >= 3 else ""


def sentences(text):
    """A line that is long or stops at a word such as "not" continues on the next one, so a wrapped negation keeps its verb."""
    def join(match):
        line = match.string[match.string.rfind("\n", 0, match.start()) + 1:match.start()]
        return " " if len(line) >= _WRAP_WIDTH or _UNFINISHED.search(line) else match.group()
    return [part.strip() for part in _SPLIT.split(_WRAPPED.sub(join, text)) if part and part.strip()]


def is_question(sentence):
    """"Under no circumstances should we deploy" inverts its verb without asking."""
    text = _NO_DOUBT.sub(" ", fold(sentence))
    asks = _ASKS.search(text)
    return bool(re.search("[?؟]", sentence) or asks and not _DENIES.search(text[:asks.end()]))


def mentions_restraint(sentence):
    text = fold(sentence)
    return bool(_FORBIDDING_AR.search(text) or re.search(r"\b" + _STOPS + r"\b", text))


def arabic_negation(text):
    """The first Arabic word in the unmarked, lower-case `text` that forbids what follows it, or None."""
    return _FORBIDDING_AR.search(text.translate(_LETTERS)) if ARABIC.search(text) else None


def may_restrict_release(message):
    """An Arabic or mixed message speaks of a release or a live system, so the lead must judge what no rule could read.
    A question counts only when it holds a word of stopping or refusing."""
    if not ARABIC.search(message):
        return False
    for part in sentences(message):
        text = fold(part)
        restrained = mentions_restraint(part) or bool(_BEFORE.search(text) or _KEEP.search(text))
        if (restrained or not is_question(part)) and (_RELEASE.search(text) or restrained and _VERSION.search(text)):
            return True
    return False


def _unless_denied(match):
    """"Lift the hold and deploy" holds nothing, while "do not lift the deploy hold" still does."""
    before = match.string[:match.start()]
    return match.group() if _BEFORE.search(before) or _FORBIDDING_AR.search(before) else " "


def holds_deploy(sentence):
    """The sentence forbids, stops or defers a deploy. A plain question does not; "can you not deploy?" does."""
    text = _EDITS.sub(r"\1", _LABEL.sub(" ", _LIFTING.sub(_unless_denied, _DEPLOYED.sub(" ", _NO_DOUBT.sub(" ", fold(sentence))))))
    if _NO_SHIP.search(text):
        return True
    if not _DEPLOY.search(text) or grants_deploy(sentence) or (is_question(sentence) and not _POLITE_STOP.search(text)):
        return False
    last = [(part, found[-1].start()) for part in re.split(r"\bbut\b", text) if (found := list(_DEPLOY.finditer(part)))]
    return bool(_FORBIDS_AR.search(text) or _HELD.search(text) or any(_BEFORE.search(part[:start]) for part, start in last))


# ---- plain permission: a closed grammar over the whole message
# A word stays out when it can also report ("done", نزل, نفذ, وافقت) or name a thing ("deploy update"): the reader cannot tell.
def _words(text):
    return "(?:" + "|".join(text.replace("_", r"\s").split()) + ")"


PLAIN_MAX_CHARS = 400
_AL = r"(?:ال ?)?"
_YES = _words(r"yes yeah yep ok okay sure (?:great|perfect|agreed|confirmed|approved)$ alright go_ahead(?!\s(?:with|on)\b) تمام ايوه ايوا اه نعم"
              r" ماشي اوكي يلا_بينا يلا طيب خلاص موافق(?!\s(?:علي|ب)) اتفضل معلش")
_POLITE = _words("please pls kindly thanks thank_you من_فضلك لو_سمحت لو_سمحتي يا_ريت رجاء شكرا بقي")
_NOW = _words("now right_now immediately asap today دلوقتي دلوقت الان حالا فورا النهارده اليوم")
_ID = r"(?:`?(?:v\d+(?:\.\d+)*|\d+(?:\.\d+)+|(?=[a-f]*\d)[0-9a-f]{7,40})`?|[abd-su-z]\d{1,2})"
_NAME = _words("api backend frontend app web main master")
_NOUN = _words("version release build code app application api backend frontend web service services server change changes fix fixes update updates"
               " main master branch commit work")
_WHAT = ("(?:it|them|this|that|these|everything|all|both|(?:version )?" + _ID + "|" + _NAME +
         r"|(?:the|this|that|these|our|my|your|all|both|latest)(?: (?:the|our|my|latest|new|current|full|entire|whole|" + _ID + "|" + _NAME + ")){0,3} " + _NOUN + ")")
_WHAT_AR = ("(?:" + _words("ده دي دول هذا هذه كله كلها كل_حاجه") + r"|(?:(?:ل|لل|ال) ?)?(?:" + _NAME + "|" + _ID + ")|(?:(?:ال|لل|اخر )" +
            _words("نسخه اصدار تعديل تعديلات تحديث تحديثات تغييرات كود خدمه خدمات باك باكند باك_اند فرونت فرونت_اند شغل تطبيق مشروع اصلاح اصلاحات") + "|(?:ال|لل) ?" + _NOUN + ")" +
            r"(?: (?:الجديده?|الاخيره?|دي|ده|هذه|هذا)){0,2})")
_AND = r"(?: (?:and )?(?:together|" + _WHAT + r")){0,3}"
_AND_AR = r"(?: و? ?" + _WHAT_AR + r"){0,3}"
_TO_PROD = (r"(?: (?:(?:to|on|into) (?:the )?(?:production|prod|live)(?: (?:server|environment))?"
            r"|(?:(?:علي|الي) ?" + _AL + r"|ع ?ال ?|لل ?|ل)(?:بيئه )?" + _AL + r"(?:production|prod|live|برودكشن|بروداكشن|انتاج|لايف)))")
_DEPLOYING = r"(?:deploy|deployment|دي?بلوي|نشر)"
_HOLD_EN = r"(?:(?:production |deploy |deployment |release )*(?:hold|freeze|ban)|(?P<id>c\d+))"
_DEPLOYS = re.compile("|".join((
    r"(?:(?:just|also|let'?s|you can|you may|you are authori[sz]ed to|i authori[sz]e you to) )?(?:(?:re)?deploy(?! (?:ده|دي|هذا|هذه)\b)(?:" + _AND_AR + "|" + _AND + ")" + _TO_PROD + "?"
    r"|(?:ship|push|release|roll out) " + _WHAT + _AND + _TO_PROD + "|(?:push|roll out)" + _TO_PROD +
    r"|(?:do|start|run|perform) (?:the |a )?(?:(?:safe|full|production|prod) )?(?:deploy|deployment|production release)" + _TO_PROD + "?|go live)",
    r"i (?:hereby )?(?:approve|authori[sz]e) (?:the |this )?(?:production )?(?:deploy|deployment)",
    # "remove the hold" may mean a call on hold and شيل التعليق a comment, so all but "lift the hold" name the deploy
    r"lift (?:the |this |that )?hold|(?:lift|remove|cancel|drop|clear|release(?= (?:the|this|that)))(?: the| this| that)? "
    r"(?:(?:production |deploy |deployment |release )+(?:hold|freeze|ban)|c\d+)",
    r"ارفع " + _AL + r"(?:حظر|هولد|hold)|(?:ارفع|شيل|الغ|ازل) " + _AL + r"(?:حظر|منع|ايقاف|هولد|hold) (?:عن )?" + _AL + _DEPLOYING +
    "|(?:ارفع|شيل|الغ|ازل) " + _AL + r"deploy(?:ment)? (?:hold|freeze|ban)",
    r"(?:انشر(?:ه|ها|هم|وا|وه|وها)?|(?:اعمل|اعملوا|ابدا)\s" + _AL + _DEPLOYING + r"|قم\sب ?" + _AL + _DEPLOYING + r"|(?:يرجي|ارجو|يمكنك)\s" + _AL + r"نشر|تفضل\sب ?" + _AL + "نشر"
    r"|(?:عايزك|عاوزك|اريدك ان|اريد منك ان|يمكنك ان)\s(?:تنشر(?:ه|ها)?|تعمل\s" + _AL + _DEPLOYING + "))(?: " + _NOW + ")?(?:" + _AND_AR + "|" + _AND + ")"
    + _TO_PROD + "?",
    r"deploy" + _TO_PROD,
    r"(?:انا )?(?:موافق|اوافق)\s(?:علي|ب) ?" + _AL + _DEPLOYING + _TO_PROD + "?")))
_CHORE = re.compile(r"(?:commit|merge|push|build|test)(?: " + _WHAT + r")?(?: (?:to|into) (?:main|master))?|(?:خلص|كمل|انهي|راجع|اختبر|جرب)\s" + _AL +
                    r"(?:شغل|عمل|مهمه|كود|work|task|code)|اختبر|جرب|قم بالمراجعه|اعمل\s(?:commit|merge|push|build|review)")
_MORE = re.compile("(?:" + _WHAT + "|" + _NOUN + "|" + _WHAT_AR + ")(?: together)?" + _TO_PROD + "?")
_LEADS = re.compile(r"^(?:" + _YES + "|" + _POLITE + "|" + _NOW + r"(?<!today)(?<!النهارده)(?<!اليوم))(?:\s+|$)")
_TRAILS = re.compile(r"(?:^|\s+)(?:" + _POLITE + "|" + _NOW + r")$")
_STEP = re.compile(r"(?:\s*[,;!]+\s*|\s*\.(?=\s|$)\s*|\s+)(?:and then|and|then|ثم|وبعدين)\s+|\s*[,;!]+\s*|(?<!\.)\.(?=\s|$)\s*"
                   r"|\s+و(?=(?:انشر|اعمل|نفذ|ارفع|قم|كمل|تابع|ابدا|استمر|واصل)\b)")
# First person ("shall I", "I will") and past tense that folding would turn into an instruction.
_NOT_TOLD = re.compile(r"(?<!\w)[وف]?(?:أ(?:نشر|عمل|نفذ|بدأ|بدا|رفع|تابع|واصل|ستمر)|[أا]لغى|ألغي(?!\w)|[أا]بد[اى](?!\w))")
_PRESENT = re.compile("(?<!\\w)و?[اٱ][\\w\u064b-\u0652]*\u064f(?![\\w\u064b-\u0652])")          # انشرُ is "I deploy"
_VOWELS = re.compile("[\u064e-\u0650\u0652\u0670]")


# "Deploy, confirmed" may as well be a report.
_CONFIRMED_AFTER = re.compile(r"(?:deploy|نشر).*\b(?:approved|confirmed|agreed|great|perfect|خلاص|تمام)\b")


# "Come on, let us deploy" is an instruction; "do we deploy" without يلا is not.
_LETS = re.compile(r"\bيلا(?: بينا)? ن(?=(?:نشر|عمل|كمل|تابع)\w{0,2}\b)")
_CONTROL = re.compile(r"\bc\d+\b")


def _strip_courtesies(step):
    before = None
    while before != step:
        before, step = step, _TRAILS.sub("", _LEADS.sub("", step, count=1))
    return step


def _steps(text):
    """The message as folded steps without courtesies; None when its length or form rules a plain instruction out."""
    if len(text) > PLAIN_MAX_CHARS or _NOT_TOLD.search(unmark(text)) or _PRESENT.search(text):
        return None
    folded = _LETS.sub("ا", " ".join(fold(text).replace("،", ",").replace("؛", ";").split()))
    return [_strip_courtesies(step) for step in _STEP.split(re.sub(r"^(?:(?:no|لا),|and|then)\s", "", folded)) if step]


def grants_deploy(message, control_id=None):
    """The whole message is a plain instruction to deploy to production, or anywhere, or to lift the hold. A hold it names
    must be `control_id`."""
    steps, granted = _steps(message) or (), False
    ids = set(_CONTROL.findall(fold(message)))
    if steps and (_CONFIRMED_AFTER.search(fold(message)) or control_id and ids - {control_id.lower()}):
        return False
    for step in steps:
        if _DEPLOYS.fullmatch(step):
            granted = True
        elif step and not _CHORE.fullmatch(step) and not (granted and _MORE.fullmatch(step)):
            return False
    return granted


# ---- pause and approval in Arabic; the English patterns live in stop_guard
_OPENING = r"^\W*(?:(?:من فضلك|لو سمحت|طيب|خلاص|يا ريت|لا(?=\s*[,،]))\s*[,،]?\s*)?"
_JOB = r"(?:(?:ال ?)?(?:شغل|عمل|تنفيذ|مهمه|مهام|تاسك|خطه|work|task|plan))"
_TAIL = (r"(?=(?:\s+(?:ده|دي|هذه|هذا|الحالي|الحاليه|كله|كلها|خالص|الان|حاليا|دلوقتي|حالا|فورا|شويه|شوي|قليلا|لحظه|ثانيه|دقيقه|كده|بس|موقتا|مؤقتا|النهارده|اليوم|هنا|بقي"
         r"|من فضلك|لو سمحت|please|(?:علي|في|ل) ?(?:ال)?(?:t\d+|" + _JOB + r"|تعديل)|t\d+|و\w*|and|then)\b)*?\s*(?:$|[.!,،;؛]|\s(?:و\w*|and|then|t\d+|%s)\b))")
_UNTIL = r"(?:لحد|لغايه|حتي)"
_WORK_AR = r"(?:" + _JOB + r"|كل (?:حاجه|شيء|" + _JOB + r"))"
_TARGET = r"\s+(?:(?:عن|في|ب) ?)?(?:هذه |هذا )?" + _WORK_AR
PAUSE_AR = re.compile(
    "(?:" + _CLAUSE + r"(?:وقف|اوقف|توقف|علق|بطل|الغ|الغي|استني|انتظر|كفايه)(?:وا|ي|ه|ها)?" + _TARGET +
    r"|\b(?:(?:لا|بلاش) (?:تكمل|تتابع|تستمر|تواصل|تنفذ|تبدا)\w{0,2}|م(?:ا\s?)?(?:تكمل|تستمر|تنفذ|تبدا)\w{0,3}ش)(?:" + _TARGET + ")?"
    r"|\bاعمل\s+(?:pause|stop|hold)(?:\s+(?:لل ?|ل ?)" + _JOB + r")?)" + _TAIL % _UNTIL +
    "|" + _OPENING + r"(?:وقف|اوقف|توقف|الغ|الغي|استني|استنا|انتظر|كفايه|wait(?=\s+(?:شوي|لحظه|ثانيه|دقيقه)))(?:وا|ي|ه|ها|ني)?(?:\s+عليا?(?=\s*(?:$|[.!,،])))?" +
    _TAIL % (_UNTIL + r"(?: ما)? (?:ا(?!ل)\w+|\w+تي|بكره|الصبح)|م\w+ش"))        # "wait until I ...", not "until the page loads"
REASK_AR = re.compile(r"(?:^\W*|\b(?:هل|تحب|تحبي|عايزني|عاوزني|تريدني ان|تريد ان)\s+)(?:ابدا|اكمل|انفذ|اتابع|استمر)\b")
_PART = (r"(?:(?:ب|ل|لل)?" + _AL + _words(
    "the this that it all everything both my our your whole full entire proposed plan plans proposal design approach work task tasks recommendation recommendations implementation investigation project scope as with clarifications above"
    " remaining rest again on in"
    " خطه خطط شغل عمل تنفيذ مهمه مهام تاسك مقترح مقترحه اقتراح تصميم تعديل تعديلات دي ده دول هذا هذه كل كله كلها جميع كامل كامله مشروع باقي"
    " علي في زي ما_هي") + r"|بالكامل|(?:rows? )?t\d+|c\d+|(?:plan|خطه|الخطه) \d+)")
_PARTS = r"(?: " + _PART + r"){0,12}"
_PLAN = _words("plan proposal design approach implementation scope")
_WORK = re.compile("|".join((
    r"(?:(?:i|we) (?:hereby |now )?)?(?:approve|authori[sz]e)" + _PARTS,
    r"approved(?: to (?:proceed|start|begin|continue)| (?:as|with)(?= ))" + _PARTS,
    r"(?:the |this |your )?(?:proposed )?" + _PLAN + r"(?: \d+)? is (?:now )?approved(?: (?:as|with)(?= )" + _PARTS + ")?",
    r"(?:let'?s )?(?:go ahead|resume|continue|proceed|carry on|keep going|unpause|start|begin|implement|execute|ship)" + _PARTS,
    r"ال ?(?:خطه|مقترح|تصميم|plan|design|proposal) (?:معتمده?|موافق عليها?|approved)", r"lgtm|sounds good|do it",
    r"(?:lift|remove|cancel|drop|clear|release(?= (?:the|this|that)))(?: the| this| that)?(?: (?:plan|project|work|task|t\d+))? (?:pause|c\d+)|lift (?:the |this |that )?hold",
    r"(?:ارفع|شيل|الغ) " + _AL + r"(?:ايقاف|وقف|توقف|pause)",
    r"(?:انا )?(?:موافق|اوافق)" + _PARTS,
    r"(?:كمل|اكمل|تابع|واصل|استانف|نفذ|ابدا|اتفضل)(?:ه|ها|وا)?" + _PARTS, r"استمر(?: (?:في|ب)" + _PARTS + ")?")))
_YES_ALONE = re.compile(r"\b(?:yes|approved|confirmed|agreed|go ahead|نعم|موافق|ايوه|اتفضل)\b")
_STILL_OPEN = re.compile(r"t\d+(?: and t\d+)* (?:still )?needs? (?:a )?review")
_ROW = re.compile(r"\bt\d+\b")
_ONE_TASK = re.compile(r"\b(?:ال ?)?(?:task|مهمه|تاسك)\b")
_TASK = r"(?:this|the current) (?:task|ledger)"
_NARROW = re.compile(
    r"(?:actually )?(?:(?:the |this )?" + _HOLD_EN + r" (?:(?:only|just) (?:covers|applies to|is for) " + _TASK + "|(?:covers|applies to|is for) (?:(?:only|just) "
    + _TASK + "|" + _TASK + r" only)|is limited to (?:only )?" + _TASK + ")"
    r"|(?:limit|narrow) (?:the |this )?" + _HOLD_EN.replace("<id>", "<id2>") + " to (?:(?:only|just) )?" + _TASK + "(?: only)?"
    r"|" + _AL + r"(?:حظر|منع|ايقاف|هولد|hold)(?: " + _AL + _DEPLOYING + r")? (?:علي|يخص|يقتصر علي) " + _AL + r"(?:مهمه|تاسك|task) (?:دي|ده|هذه|الحاليه) (?:بس|فقط))")
_ROWS = r"(?: (?:the|this|task|tasks|row|rows|and|t\d+|المهمه|التاسك|المهام))+"
_NARROW_PAUSE = re.compile(
    r"(?:actually )?(?:(?:just|only) (?:pause|stop|halt|hold)" + _ROWS + r"(?: (?:only|specifically|for now|instead))*"
    r"|(?:pause|stop|halt|hold)(?: only| just)" + _ROWS + "|(?:pause|stop|halt|hold)" + _ROWS + r" only"
    r"|the pause (?:covers|applies to|is for)(?: (?:only|just)" + _ROWS + "|" + _ROWS + r" only)"
    r"|(?:وقف|اوقف)" + _ROWS + r" (?:بس|فقط))")


def _fits(named, rows):
    """Rows the user named are the only rows the control may touch; `rows` is None for a whole task or project."""
    return not named or (rows is not None and {row.lower() for row in rows} <= named)


def permits_work(text, rows=None, control_id=None, project=False):
    """The whole message plainly approves or resumes work. The rows, control or single task it names must be the one meant."""
    steps = [step for step in _steps(text) or [None] if step != ""]
    waiting = [step for step in steps if step and _STILL_OPEN.fullmatch(step)]
    steps = [step for step in steps if step not in waiting]
    found = [step and _WORK.fullmatch(step) for step in steps]
    if not all(found) or _VOWELS.search(text) or not (steps or _YES_ALONE.search(fold(text))):
        return False
    if project and _ONE_TASK.search(fold(text)):
        return False
    named, ids = set(_ROW.findall(" ".join(steps))), set(_CONTROL.findall(fold(text)))
    if waiting and (not named or named & set(_ROW.findall(" ".join(waiting)))):
        return False
    return _fits(named, rows) and ids <= {(control_id or "").lower()}


def narrows(text, kind, rows=None, control_id=""):
    """The whole message says that this hold covers this task only, or that the pause covers exactly the rows it names."""
    steps = [step for step in _steps(text) or () if step]
    if kind == "deploy_hold":
        found = len(steps) == 1 and _NARROW.fullmatch(steps[0])
        return bool(found) and {found["id"], found["id2"]} <= {None, control_id.lower()}
    text = " and ".join(steps)
    named = set(_ROW.findall(text))
    return bool(_NARROW_PAUSE.fullmatch(text)) and named == {row.lower() for row in rows or ()}
