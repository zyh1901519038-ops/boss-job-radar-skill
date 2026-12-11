"""BOSS 直聘城市编码表与精准岗位链接解析。

内置「全国」及 121 座主要城市（共 122 个标准编码）；
对于不在内置列表中的自定义城市/区县，自动回退为全国编码并将地名拼入搜索关键词。
"""

from __future__ import annotations

from urllib.parse import urlencode, urljoin

BOSS_BASE_URL = "https://www.zhipin.com"
BOSS_JOB_SEARCH_URL = f"{BOSS_BASE_URL}/web/geek/jobs"
NATIONWIDE_CITY_CODE = "100010000"

CITY_CODES: dict[str, str] = {
    "全国": NATIONWIDE_CITY_CODE,
    "北京": "101010100",
    "上海": "101020100",
    "深圳": "101280600",
    "广州": "101280100",
    "杭州": "101210100",
    "成都": "101270100",
    "武汉": "101200100",
    "南京": "101190100",
    "苏州": "101190400",
    "西安": "101110100",
    "重庆": "101040100",
    "天津": "101030100",
    "长沙": "101250100",
    "郑州": "101180100",
    "合肥": "101220100",
    "青岛": "101120200",
    "厦门": "101230200",
    "宁波": "101210400",
    "无锡": "101190200",
    "东莞": "101281600",
    "佛山": "101280800",
    "济南": "101120100",
    "大连": "101070200",
    "沈阳": "101070100",
    "哈尔滨": "101050100",
    "长春": "101060100",
    "福州": "101230100",
    "昆明": "101290100",
    "贵阳": "101260100",
    "南宁": "101300100",
    "石家庄": "101090100",
    "太原": "101100100",
    "南昌": "101240100",
    "海口": "101310100",
    "兰州": "101160100",
    "乌鲁木齐": "101130100",
    "呼和浩特": "101080100",
    "银川": "101170100",
    "西宁": "101150100",
    "拉萨": "101140100",
    # 四川主要地级市 / 自治州
    "宜宾": "101271101",
    "绵阳": "101270401",
    "德阳": "101272001",
    "泸州": "101271001",
    "南充": "101270501",
    "乐山": "101271401",
    "眉山": "101271501",
    "达州": "101270601",
    "自贡": "101270301",
    "攀枝花": "101270201",
    "内江": "101271201",
    "遂宁": "101270701",
    "广安": "101270801",
    "资阳": "101271301",
    "雅安": "101271701",
    "广元": "101272101",
    "巴中": "101270901",
    "凉山": "101271601",
    # 浙江 / 江苏 / 广东 / 福建
    "温州": "101210701",
    "嘉兴": "101210301",
    "绍兴": "101210501",
    "金华": "101210901",
    "台州": "101210601",
    "常州": "101191101",
    "徐州": "101190801",
    "南通": "101190501",
    "扬州": "101190601",
    "盐城": "101190701",
    "泰州": "101191201",
    "珠海": "101280701",
    "惠州": "101280301",
    "中山": "101281701",
    "江门": "101281101",
    "汕头": "101280501",
    "湛江": "101281001",
    "泉州": "101230501",
    "漳州": "101230601",
    "莆田": "101230401",
    # 山东 / 河南 / 湖北 / 湖南 / 安徽
    "烟台": "101120501",
    "潍坊": "101120601",
    "临沂": "101120901",
    "济宁": "101120701",
    "威海": "101121301",
    "洛阳": "101180901",
    "新乡": "101180301",
    "南阳": "101180701",
    "襄阳": "101200201",
    "宜昌": "101200901",
    "荆州": "101200801",
    "黄冈": "101200501",
    "株洲": "101250301",
    "湘潭": "101250201",
    "衡阳": "101250401",
    "岳阳": "101251001",
    "芜湖": "101220301",
    "蚌埠": "101220201",
    "阜阳": "101220801",
    # 河北 / 江西 / 广西 / 海南 / 内蒙古 / 贵州 / 云南 / 陕西 / 山西 / 东北
    "保定": "101090201",
    "唐山": "101090501",
    "廊坊": "101090601",
    "沧州": "101090701",
    "秦皇岛": "101091101",
    "邯郸": "101091001",
    "赣州": "101240701",
    "九江": "101240201",
    "上饶": "101240301",
    "桂林": "101300501",
    "柳州": "101300301",
    "三亚": "101310201",
    "包头": "101080201",
    "鄂尔多斯": "101080701",
    "遵义": "101260201",
    "大理": "101290201",
    "曲靖": "101290401",
    "咸阳": "101110201",
    "宝鸡": "101110901",
    "延安": "101110301",
    "大同": "101100201",
    "鞍山": "101070301",
    "吉林": "101060201",
    "大庆": "101050901",
}

SUPPORTED_CITIES: tuple[str, ...] = tuple(CITY_CODES)


def resolve_city(city: str) -> tuple[str, str, bool]:
    """解析城市名称，返回 (标准化城市名, 城市编码, 是否内置标准城市)。"""
    clean = city.strip()
    if not clean:
        return "全国", NATIONWIDE_CITY_CODE, True
    if clean in CITY_CODES:
        return clean, CITY_CODES[clean], True
    # 兼容末尾带“市”字的输入，例如“北京市” -> “北京”
    if clean.endswith("市") and clean[:-1] in CITY_CODES:
        trimmed = clean[:-1]
        return trimmed, CITY_CODES[trimmed], True
    return clean, NATIONWIDE_CITY_CODE, False


def build_search_params(city: str, keyword: str) -> dict[str, str]:
    """构造 BOSS 搜索参数；自定义区县自动回退全国编码并拼入关键词。"""
    clean_city, city_code, is_known = resolve_city(city)
    clean_keyword = keyword.strip()
    if not is_known:
        if clean_city not in clean_keyword:
            clean_keyword = f"{clean_city} {clean_keyword}".strip()
        return {"city": NATIONWIDE_CITY_CODE, "query": clean_keyword}
    return {"city": city_code, "query": clean_keyword}


def resolve_job_url(source_url: str, title: str, city: str) -> str:
    """解析精准岗位详情链接；无详情页链接时回退到对应的 BOSS 搜索链接。"""
    candidate = source_url.strip()
    if candidate and "/job_detail/" in candidate:
        return urljoin(BOSS_BASE_URL, candidate)
    clean_city, city_code, is_known = resolve_city(city)
    clean_title = title.strip()
    query = clean_title
    if not is_known and clean_city not in query:
        query = f"{clean_city} {query}".strip()
    return f"{BOSS_JOB_SEARCH_URL}?{urlencode({'query': query, 'city': city_code})}"


def search_cities(query: str = "") -> list[tuple[str, str]]:
    """按名称或编码子串过滤内置城市表。"""
    term = query.strip().casefold()
    if not term:
        return list(CITY_CODES.items())
    return [
        (name, code)
        for name, code in CITY_CODES.items()
        if term in name.casefold() or term in code.casefold()
    ]
