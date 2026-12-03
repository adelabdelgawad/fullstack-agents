import type { Dictionary } from "../dictionary";

export const base: Pick<Dictionary, "common" | "forms" | "table"> = {
  common: {
    export: { tooManyRows: "عدد الصفوف أكبر من الحد المسموح للتصدير. ضيّق نطاق التصفية.", failed: "فشل التنزيل. حاول مرة أخرى." },
    command: { title: "لوحة الأوامر", description: "ابحث عن أمر لتشغيله..." },
    table: { selectAll: "تحديد كل الصفوف", selectRow: "تحديد الصف" },
    actions: {
      download: "تنزيل",
      more: "المزيد", close: "إغلاق", cancel: "إلغاء", save: "حفظ", delete: "حذف", edit: "تعديل",
      rename: "إعادة تسمية", copy: "نسخ", copied: "تم النسخ", retry: "إعادة المحاولة", confirm: "تأكيد",
    },
    select: {
      placeholder: "اختر خيارًا...",
      noResults: "لم يتم العثور على نتائج.",
      clearSelection: "مسح التحديد",
    },
    multiSelect: {
      searchPlaceholder: "البحث في الخيارات...",
      noResults: "لم يتم العثور على نتائج.",
      availableOptions: "الخيارات المتاحة",
      selectAll: "(تحديد الكل",
      removeOption: "إزالة {label} من التحديد",
      clearAll: "مسح كل الخيارات المحددة وعددها {count}",
    },
    datePicker: {
      placeholder: "اختر نطاق التاريخ",
      presets: {
        title: "الفترات المحددة",
        today: "اليوم",
        yesterday: "أمس",
        last7Days: "آخر 7 أيام",
        last30Days: "آخر 30 يومًا",
        thisWeek: "هذا الأسبوع",
        thisMonth: "هذا الشهر",
      },
      timeRange: "النطاق الزمني",
      from: "من",
      to: "إلى",
      clear: "مسح",
      apply: "تطبيق",
    },
    status: { loading: "جارٍ التحميل..." },
  },
  forms: {
    selectPlaceholder: "اختر…",
    search: "بحث",
    noResults: "لم يتم العثور على نتائج",
  },
  table: {
    pagination: { showing: "عرض {from} إلى {to} من {total}", pages: "صفحات الجدول", previous: "الصفحة السابقة", next: "الصفحة التالية", page: "الصفحة {page}" },
    pageSize: { show: "عرض", perPage: "لكل صفحة", label: "الصفوف لكل صفحة" },
    search: { clear: "مسح البحث", searching: "جارٍ البحث" },
    filters: { reset: "إعادة تعيين المرشحات" },
    sort: {
      sort: "ترتيب",
      sortBy: "ترتيب حسب",
      noSortingApplied: "لم يتم تطبيق ترتيب",
      addSortingDescription: "أضف ترتيبًا لتنظيم الصفوف.",
      modifySortingDescription: "عدّل الترتيب لتنظيم الصفوف.",
      addSort: "إضافة ترتيب",
      resetSorting: "إعادة تعيين الترتيب",
      asc: "تصاعدي",
      desc: "تنازلي",
      searchFields: "البحث في الحقول...",
      noFieldsFound: "لم يتم العثور على حقول.",
    },
    viewOptions: {
      toggleColumns: "إظهار الأعمدة أو إخفاؤها",
      view: "الأعمدة",
      noColumnsFound: "لم يتم العثور على أعمدة.",
    },
  },
};
