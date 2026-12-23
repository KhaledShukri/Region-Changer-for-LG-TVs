"""Area codes of LG webOS TVs: the list, and how a code is put together.

A code is one 16-bit number (contiArea2All):
    bits 0-6    continent index
    bits 7-11   language / country group
    bits 12-15  hardware group

Most codes come from the table of https://github.com/lennylxx/lg-geolock-bypass (MIT).
"""
from collections import namedtuple

GROUPS = ["NORDIC", "NON NORDIC", "EAST EU", "WEST EU", "ETC EU", "AJ", "JA", "IL", "TW", "CO", "PA", "CN", "HK", "KR", "US",
          "CA", "MX", "HN", "BR", "CL", "PE", "AR", "EC", "JP", "EU", "IR", "PH", "BW", "CS"]
HARDWARE = ["EU", "AJ JA IL", "TW CO", "CN HK", "KR", "US", "SA", "JP"]

TESTED, REPORTED, LISTED = "tested", "reported", "listed"
# tested: used on real TVs by the makers of this tool or of the original script
# reported: someone published that this exact code worked on their TV
# listed: only copied from the original table, nobody confirmed it to us
Region = namedtuple("Region", "code en ar status")
REGIONS = [
    Region(4971, "Middle East & Africa (Gulf, Kuwait)", "الشرق الأوسط وأفريقيا (الخليج، الكويت)", TESTED),
    Region(17211, "Middle East & Africa (other hardware)", "الشرق الأوسط وأفريقيا (هاردوير تاني)", LISTED),
    Region(22282, "United States", "أمريكا", TESTED),
    Region(3637, "Russia / CIS (original code of C6, G6)", "روسيا ودول الكومنولث (الكود الأصلي لشاشات C6 و G6)", REPORTED),
    Region(3640, "Russia / CIS", "روسيا ودول الكومنولث", REPORTED),
    Region(3122, "European Union", "الاتحاد الأوروبي", REPORTED),
    Region(19461, "European Union (other hardware)", "الاتحاد الأوروبي (هاردوير تاني)", LISTED),
    Region(18362, "Canada", "كندا", LISTED),
    Region(18456, "Mexico", "المكسيك", LISTED),
    Region(18789, "Brazil", "البرازيل", LISTED),
    Region(19123, "Argentina", "الأرجنتين", LISTED),
    Region(18876, "Chile", "تشيلي", LISTED),
    Region(17560, "Colombia", "كولومبيا", LISTED),
    Region(19251, "Ecuador", "الإكوادور", LISTED),
    Region(19033, "Peru", "بيرو", LISTED),
    Region(17679, "Panama", "بنما", LISTED),
    Region(18584, "Honduras (1)", "هندوراس (1)", LISTED),
    Region(18618, "Honduras (2)", "هندوراس (2)", LISTED),
    Region(13741, "China", "الصين", LISTED),
    Region(17816, "China (other hardware)", "الصين (هاردوير تاني)", LISTED),
    Region(13869, "Hong Kong", "هونج كونج", LISTED),
    Region(17930, "Hong Kong (other hardware 1)", "هونج كونج (هاردوير تاني 1)", LISTED),
    Region(17935, "Hong Kong (other hardware 2)", "هونج كونج (هاردوير تاني 2)", LISTED),
    Region(17432, "Taiwan", "تايوان", LISTED),
    Region(19345, "Japan", "اليابان", LISTED),
    Region(15670, "Philippines", "الفلبين", LISTED),
    Region(4837, "Singapore", "سنغافورة", LISTED),
]
BY_CODE = {r.code: r for r in REGIONS}

GROUP_NAMES = {  # for codes that are not in the list, so a TV's own code still gets a name
    "NORDIC": ("Nordic countries", "دول الشمال"), "NON NORDIC": ("Europe (non Nordic)", "أوروبا (غير دول الشمال)"), "EAST EU": ("Eastern Europe", "شرق أوروبا"),
    "WEST EU": ("Western Europe", "غرب أوروبا"), "ETC EU": ("Other Europe", "أوروبا (باقي الدول)"), "AJ": ("Asia Pacific", "آسيا والمحيط الهادي"),
    "JA": ("Middle East & Africa", "الشرق الأوسط وأفريقيا"), "IL": ("Israel", "إسرائيل"), "TW": ("Taiwan", "تايوان"), "CO": ("Colombia", "كولومبيا"),
    "PA": ("Panama", "بنما"), "CN": ("China", "الصين"), "HK": ("Hong Kong", "هونج كونج"), "KR": ("Korea", "كوريا"), "US": ("United States", "أمريكا"),
    "CA": ("Canada", "كندا"), "MX": ("Mexico", "المكسيك"), "HN": ("Honduras", "هندوراس"), "BR": ("Brazil", "البرازيل"), "CL": ("Chile", "تشيلي"),
    "PE": ("Peru", "بيرو"), "AR": ("Argentina", "الأرجنتين"), "EC": ("Ecuador", "الإكوادور"), "JP": ("Japan", "اليابان"), "EU": ("European Union", "الاتحاد الأوروبي"),
    "IR": ("Iran", "إيران"), "PH": ("Philippines", "الفلبين"), "BW": ("Botswana", "بوتسوانا"), "CS": ("Russia / CIS", "روسيا ودول الكومنولث"),
}


def decode(code):
    """(continent index, group name or None, hardware name or None)"""
    group, hardware = code >> 7 & 31, code >> 12 & 15
    return code & 127, GROUPS[group] if group < len(GROUPS) else None, HARDWARE[hardware] if hardware < len(HARDWARE) else None


def encode(continent, group, hardware):
    return continent | GROUPS.index(group) << 7 | HARDWARE.index(hardware) << 12


def valid(code):
    """Only codes whose group and hardware are known: for anything else the script would have to guess the country."""
    return isinstance(code, int) and 0 < code <= 0xFFFF and None not in decode(code)


def name(code, lang="en"):
    region = BY_CODE.get(code)
    if region:
        return region.ar if lang == "ar" else region.en
    names = GROUP_NAMES.get(decode(code)[1])
    return names[lang == "ar"] if names else "?"


# What change_region.sh writes beside the code itself, so the result can be checked for every code.
COUNTRY = {"US": "USA", "CA": "CAN", "MX": "MEX", "BR": "BRA", "AR": "ARG", "CL": "CHL", "PE": "PER", "CO": "COL", "EC": "ECU", "HN": "HND", "PA": "PAN", "CN": "CHN",
           "HK": "HKG", "TW": "TWN", "KR": "KOR", "JP": "JPN", "PH": "PHL", "IL": "ISR", "EU": "DEU", "AJ": "AUS", "JA": "ZAF", "CS": "RUS"}
LANGUAGE = {"US": "langSelUS", "CA": "langSelUS", "MX": "langSelUS", "BR": "langSelBR", "CN": "langSelCN", "HK": "langSelHK", "TW": "langSelTW", "KR": "langSelKR",
            "JP": "langSelJP", "EU": "langSelEU"}


def expected(code):
    """{reply of 'verify': (field, values)} that a TV with this code must show."""
    continent, group, hardware = decode(code)
    country = COUNTRY.get(group, group)
    return {"configd": ("configs", {"tv.model.languageCountrySel": group, "tv.model.hwSettingGroup": hardware, "tv.model.continentIndx": continent}),
            "settings": ("settings", {"country": country, "smartServiceCountryCode3": country, "localeCountryGroup": LANGUAGE.get(group, "langSel" + group)})}
