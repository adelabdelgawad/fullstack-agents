import type { Dictionary } from "../dictionary";

export const chat: Dictionary["chat"] = {
  addMenu: {
    uploadShortcut: "Ctrl+U",
    add: "إضافة",
    skills: "المهارات",
    noSkills: "لا توجد مهارات متاحة",
    upload: "رفع ملفات أو إضافتها",
    knowledge: "معرفة الشركة",
    webSearch: "البحث في الويب",
    connectors: "الموصلات",
    manage: "إدارة الموصلات"
  },
  approvalCard: {
    tool: "يريد Claude استخدام {tool}",
    connectorTool: "يريد Claude استخدام {tool} من {name}",
    less: "عرض أقل",
    more: "عرض المزيد",
    failed: "لم تُرسل إجابتك. حاول مرة أخرى.",
    deny: "رفض",
    always: "السماح دائمًا",
    once: "السماح مرة واحدة",
    escape: "Esc",
    alwaysShortcut: "Ctrl+Shift+Enter",
    onceShortcut: "Ctrl+Enter"
  },
  html: {
    preview: "معاينة HTML"
  },
  artifactDownload: {
    printTitle: "{title} (طباعة)",
    download: "تنزيل",
    html: "ملف HTML",
    pdf: "PDF (طباعة)"
  },
  artifactPanel: {
    view: "العرض",
    preview: "معاينة",
    code: "الكود",
    copyCode: "نسخ الكود",
    full: "فتح بملء الشاشة",
    close: "إغلاق اللوحة"
  },
  htmlPreview: {
    close: "إغلاق المعاينة",
    view: "العرض",
    showPreview: "عرض المعاينة",
    showCode: "عرض الكود",
    preview: "معاينة",
    code: "الكود",
    copyCode: "نسخ الكود",
    openFull: "فتح بملء الشاشة",
    full: "ملء الشاشة"
  },
  incognito: {
    leave: "مغادرة التصفح المتخفي",
    chat: "محادثة متخفية",
    greeting: "أنت في وضع التصفح المتخفي",
    description: "لا تظهر المحادثات المتخفية في سجلك وتُحذف خلال 24 ساعة.",
    note: "محادثة متخفية. ستُحذف هذه المحادثة خلال 24 ساعة."
  },
  reconnectBanner: {
    failed: "تعذّر تسجيل الدخول. حاول مرة أخرى.",
    stopped: "توقف اتصالك بـ {name}. أعد الاتصال للمتابعة.",
    connecting: "جارٍ الاتصال…",
    reconnect: "إعادة الاتصال",
    dismiss: "إخفاء"
  },
  connectorsFlyout: {
    updateFailed: "لم يُحدّث الموصل. حاول مرة أخرى.",
    connectFailed: "لم يُوصل الموصل. حاول مرة أخرى.",
    connectors: "الموصلات",
    none: "لا توجد موصلات متصلة",
    reconnect: "يحتاج إلى إعادة الاتصال",
    use: "استخدام {name} في المحادثات"
  },
  feedbackButtons: {
    failed: "تعذّر حفظ الملاحظات. حاول مرة أخرى.",
    good: "إجابة جيدة",
    bad: "إجابة سيئة",
    better: "ما الذي يمكن تحسينه؟",
    comment: "تعليق اختياري على الإجابة",
    placeholder: "أضف تعليقًا (اختياري)",
    skip: "تخطي",
    send: "إرسال"
  },
  promptPicker: {
    failed: "تعذّر تحميل التوجيهات. أعد تحميل الصفحة.",
    loading: "جارٍ تحميل التوجيهات…",
    saved: "التوجيهات المحفوظة",
    none: "لا توجد توجيهات مطابقة."
  },
  retryMenu: {
    another: "إعادة المحاولة بنموذج آخر"
  },
  markdown: {
    building: "جارٍ إنشاء المعاينة…",
    open: "فتح {title}",
    interactive: "تفاعلي · HTML"
  },
  messageActions: {
    previous: "الإصدار السابق",
    next: "الإصدار التالي"
  },
  composerLimitNote: {
    reached: "لقد بلغت الحد اليومي. يُعاد تعيينه الساعة 12:00 صباحًا بتوقيت القاهرة.",
    used: "لقد استخدمت {percent}% من الحد اليومي."
  },
  attachmentChip: {
    tooMany: "يمكنك إرفاق ملفات بحد أقصى: {count}.",
    tooLarge: "أكبر من حد المعاينة",
    failed: "تعذّر تحميل المعاينة.",
    previewName: "معاينة {name}",
    preview: "معاينة",
    download: "تنزيل {name}",
    generated: "مُنشأ",
    remove: "إزالة {name}"
  },
  modelPicker: {
    effort: "مستوى الجهد",
    description: "الجهد الأعلى يمنح إجابات أكثر تفصيلًا، لكنه يستغرق وقتًا أطول ويستهلك حدودك أسرع.",
    recommended: "موصى به",
    usage: "استهلاك 6 أضعاف أو أكثر",
    model: "النموذج",
    more: "نماذج أخرى"
  },
  composer: {
    skill: "المهارة: {skill}",
    removeSkill: "إزالة المهارة",
    attachments: "المرفقات",
    message: "الرسالة",
    noModels: "لا توجد نماذج متاحة.",
    write: "اكتب رسالة…",
    stop: "إيقاف الإجابة",
    send: "إرسال الرسالة"
  },
  messageList: {
    stopped: "توقف",
    error: "حدث خطأ. حاول مرة أخرى.",
    summary: "تُلخّص الرسائل السابقة للنموذج",
    complete: "اكتملت الإجابة"
  },
  chatProvider: {
    progress: "لا تزال الإجابة قيد الإنشاء.",
    stopped: "توقف.",
    failed: "تعذّر إرسال الرسالة."
  },
  sourceChips: {
    deleted: "{label} (محذوف)"
  },
  starterButtons: {
    starters: "اقتراحات لبدء المحادثة"
  },
  home: {
    morning: "صباح الخير، {name}",
    afternoon: "طاب نهارك، {name}",
    evening: "مساء الخير، {name}"
  },
  artifactPage: {
    by: "شاركها {name}"
  },
  share: {
    org: "أي شخص في الأندلس",
    restricted: "أنت فقط"
  },
  models: {
    low: "منخفض",
    medium: "متوسط",
    high: "مرتفع",
    xhigh: "إضافي",
    max: "أقصى"
  },
  turns: {
    reconnecting: "جارٍ إعادة الاتصال…",
    running: "جارٍ تشغيل الكود",
    connector: "جارٍ استخدام موصل…",
    searching: "جارٍ البحث في الويب…",
    summary: "جارٍ تلخيص الرسائل السابقة",
    thinking: "جارٍ التفكير",
    building: "جارٍ إنشاء الصفحة",
    seconds: "{seconds}ث",
    minutes: "{minutes}د {seconds}ث"
  },
  progressLine: {
    stepsOne: "· الخطوات: {count} ",
    stepsOther: "· الخطوات: {count} "
  },
  stream: {
    fallback: "حدث خطأ. حاول مرة أخرى.",
    interrupted: "انقطعت الإجابة."
  },
  actions: {
    badId: "تعذّر العثور على هذا العنصر. أعد تحميل الصفحة.",
    rating: "اختر تقييمًا واجعل تعليقك أقل من 2000 حرف.",
    feedbackSave: "تعذّر حفظ الملاحظات. حاول مرة أخرى.",
    feedbackClear: "تعذّر مسح الملاحظات. حاول مرة أخرى.",
    model: "اختر نموذجًا وحاول مرة أخرى.",
    start: "تعذّر بدء المحادثة. حاول مرة أخرى.",
    title: "أدخل عنوانًا لا يتجاوز 200 حرف.",
    nothing: "لا يوجد ما يمكن تغييره.",
    update: "تعذّر تحديث المحادثة. حاول مرة أخرى.",
    version: "تعذّر تبديل الإصدار. حاول مرة أخرى.",
    delete: "تعذّر حذف المحادثة. حاول مرة أخرى.",
    groupName: "أدخل اسم مجموعة لا يتجاوز 80 حرفًا.",
    groupCreate: "تعذّر إنشاء المجموعة. حاول مرة أخرى.",
    groupRename: "تعذّر تغيير اسم المجموعة. حاول مرة أخرى.",
    groupDelete: "تعذّر حذف المجموعة. حاول مرة أخرى."
  },
  artifactActions: {
    badId: "تعذّر العثور على هذه النتيجة. أعد تحميل الصفحة.",
    nothing: "لا يوجد ما يمكن مشاركته.",
    prepare: "تعذّر تجهيز النتيجة للمشاركة. حاول مرة أخرى.",
    load: "تعذّر تحميل إعدادات المشاركة. حاول مرة أخرى.",
    choose: "اختر من يمكنه فتح هذه النتيجة.",
    access: "تعذّر تغيير الوصول. حاول مرة أخرى.",
    username: "أدخل اسم مستخدم.",
    add: "تعذّر إضافة هذا الشخص. حاول مرة أخرى.",
    remove: "تعذّر إزالة هذا الشخص. حاول مرة أخرى."
  },
  shareDialog: {
    loadFailed: "تعذّر تجهيز المشاركة. تحقق من اتصالك وحاول مرة أخرى.",
    general: "الوصول العام",
    org: "يمكن لأي شخص مسجّل الدخول في الأندلس ويحمل الرابط فتح هذه النتيجة.",
    restricted: "يمكنك أنت والأشخاص المذكورون أعلاه فقط فتح هذه النتيجة.",
    link: "رابط المشاركة",
    copyLink: "نسخ الرابط",
    manual: "اضغط Ctrl+C لنسخ الرابط المحدد.",
    actionFailed: "تعذّر حفظ هذا التغيير. تحقق من اتصالك وحاول مرة أخرى.",
    people: "الأشخاص الذين لديهم وصول",
    html: "تنزيل HTML",
    pdf: "حفظ بصيغة PDF",
    options: "خيارات المشاركة",
    share: "مشاركة",
    export: "تصدير",
    preparing: "جارٍ التجهيز…",
    result: "مشاركة النتيجة"
  },
  sharePeople: {
    you: "{name} (أنت)",
    owner: "المالك",
    remove: "إزالة {name}",
    add: "إضافة أشخاص",
    placeholder: "أضف أشخاصًا بالاسم أو اسم المستخدم أو البريد الإلكتروني",
    searching: "جارٍ البحث…",
    none: "لم يُعثر على أشخاص.",
    failed: "تعذّر البحث في الدليل.",
    results: "نتائج الدليل"
  }
};
