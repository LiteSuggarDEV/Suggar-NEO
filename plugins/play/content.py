"""玩法内容库：海龟汤题库、今日鱼卡片与静态玩法教程。

只放静态数据与纯函数，不依赖数据库与 NoneBot，方便后续扩充。
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = [
    "FISH_BY_ID",
    "FISH_CARDS",
    "RARITY_ORDER",
    "SOUP_BANK",
    "FishCard",
    "SoupCard",
    "build_play_guide",
    "pick_soup_card",
]

_RNG = random.Random()


@dataclass(frozen=True, slots=True)
class SoupCard:
    """一道海龟汤：汤面给玩家，汤底与提示只在主持时使用。"""

    key: str
    surface: str
    truth: str
    hints: tuple[str, ...] = ()


SOUP_BANK: tuple[SoupCard, ...] = (
    SoupCard(
        key="turtle_soup",
        surface="一个男人走进餐馆，点了一碗海龟汤。他只喝了一口，放下勺子，走出门去自杀了。为什么？",
        truth=(
            "多年前他和父亲、朋友出海遇险，在海上漂流多日。朋友说捕到一只海龟煮了汤，"
            "他靠那碗汤活了下来。今天他第一次喝到真正的海龟汤，味道完全不同——"
            "他终于明白，当年那碗汤里的不是海龟，是父亲用自己的肉煮的。"
        ),
        hints=(
            "问题出在汤的味道上，不在餐馆。",
            "他以前喝过一次“海龟汤”，那一次救了命。",
            "当年那碗汤里的“海龟”，其实是他的父亲。",
        ),
    ),
    SoupCard(
        key="elevator",
        surface=(
            "她住在十楼。每天早上坐电梯到一楼上班；晚上回家，电梯里有人时她按十楼，"
            "只有她一个人时却按七楼，再走楼梯上去。为什么？"
        ),
        truth="她个子太矮，伸手只够得到七楼的按钮。有别人在时她可以请人帮忙按十楼；只有自己时够不着，只能坐到七楼再爬三层楼梯。",
        hints=(
            "和她的身高有关。",
            "她不是不想按十楼，是够不到。",
            "有别人在场时，她可以请人帮忙。",
        ),
    ),
    SoupCard(
        key="funeral",
        surface="姐妹俩在母亲的葬礼上遇到一个英俊的陌生男人。几天后，姐姐死了，是妹妹动的手。为什么？",
        truth="妹妹并不认识那个男人，她只是想再见到他——于是杀了姐姐，让葬礼重演一次。",
        hints=(
            "妹妹和那个男人并不认识。",
            "她只是想再见到他。",
            "什么样的场合能让人再次出现？",
        ),
    ),
    SoupCard(
        key="waterweed",
        surface=(
            "母女俩在河边租船游玩。女儿把手伸进水里摸了摸，说：“爸爸骗人，这里根本没有水草。”"
            "母亲脸色一变，立刻报了警。为什么？"
        ),
        truth=(
            "父亲早些时候在这片水域失踪，搜救结论是“被水草缠住”。可这片水里根本没有水草——"
            "女儿摸到的“水草”是人的头发，父亲的遗体就在船底。"
        ),
        hints=(
            "父亲之前在这片水域出过事。",
            "女儿摸到的不是植物。",
            "搜救给出的失踪原因，和女儿的话对不上。",
        ),
    ),
    SoupCard(
        key="payphone",
        surface=(
            "深夜，他家里的座机响了。接起来对方没说话，只有风声和规律的滴答声。"
            "他听了几秒，立刻报了警。为什么？"
        ),
        truth=(
            "他住在很偏的地方，座机号码没几个人知道。那滴答声是自家门外漏水水管的动静，"
            "风声是室外的声音——有人就在他家楼下，用附近的公用电话打给他，看着他的窗。"
        ),
        hints=(
            "他听到的滴答声很熟悉。",
            "打电话的人离他很近。",
            "没几个人知道的号码，突然有人打了进来。",
        ),
    ),
    SoupCard(
        key="the_lamp",
        surface=(
            "他每天出门前都会回头看一眼家里的灯。某天他照旧看了一眼，然后直接锁门走了，"
            "再也没回头。邻居说，他终于放心了。为什么？"
        ),
        truth="他和失明的母亲同住，出门留灯是为了让母亲知道家里有人、不害怕。那天母亲去世了，灯再没有要留的理由。",
        hints=(
            "灯不是为他自己留的。",
            "家里以前还有另一个人。",
            "那个人再也看不见灯了。",
        ),
    ),
    SoupCard(
        key="the_coin",
        surface="他在便利店买了一瓶水，店员找回一枚硬币。他盯着那枚硬币看了很久，然后哭了。为什么？",
        truth=(
            "他失明了很多年，前几天刚做完手术。这是他这辈子第一次亲眼看清一枚硬币——"
            "很普通的一枚硬币，却是他人生里第一次“看见”的东西。"
        ),
        hints=(
            "他以前看不见。",
            "这是他第一次见到硬币的样子。",
            "他哭不是因为丢了钱。",
        ),
    ),
    SoupCard(
        key="quiet_piano",
        surface=(
            "他每天中午都会让家里准时响起一首钢琴曲，好让外人以为家里有人。对门邻居上周搬走了。"
            "今天中午，那首熟悉的曲子却比预定时间提前一个小时响了起来。他立刻报了警。为什么？"
        ),
        truth="曲子是他用家里的播放器定时设置的。今天提前响，说明有人进过他家、动过播放器——那人可能还在屋里，或者刚走。",
        hints=(
            "曲子是谁设置的定时播放？",
            "提前响起说明播放器被人动过。",
            "邻居搬走只是背景，不是原因。",
        ),
    ),
    SoupCard(
        key="the_photo",
        surface="老人整理旧物时翻出一张全家福，数了一遍又数了一遍，突然哭了。为什么？",
        truth=(
            "他一直以为自己有六个孩子。多年前的火灾里，小女儿冲进火场救他，没能出来。"
            "他头部受伤、记忆模糊，几十年来一直把那个位置空着，逢人就说“我还有个孩子在外面”。"
            "照片上从头到尾只有五个人。"
        ),
        hints=(
            "他在数照片上的人。",
            "他一直以为家里有六个孩子。",
            "多的那一个孩子，已经不在了。",
        ),
    ),
    SoupCard(
        key="birthday_sms",
        surface=(
            "他的手机每年都会在同一个日子收到一条“生日快乐”的短信，发件号码是空号。"
            "今年他回了一句话，第二天就搬走了。为什么？"
        ),
        truth=(
            "短信是他去世多年的母亲生前设的定时短信，号码早被注销，他一直不敢回复。"
            "今年他回了一句“我想你了”，第二天就搬走了——那个号码回了信，"
            "回了一句只有母子俩才知道的话，而那边的人不该知道。"
        ),
        hints=(
            "短信是有人提前替他设好的。",
            "他一直把发件号码当成空号。",
            "今年的回复说明，号码那边有人在。",
        ),
    ),
)


def pick_soup_card(
    *, exclude: Iterable[str] = (), rng: random.Random | None = None
) -> SoupCard:
    """随机挑一道不在 ``exclude`` 里的汤；全都用过时退回全题库。"""
    used = set(exclude)
    pool = [card for card in SOUP_BANK if card.key not in used] or list(SOUP_BANK)
    chooser = rng if rng is not None else _RNG
    return chooser.choice(pool)


@dataclass(frozen=True, slots=True)
class FishCard:
    """一张今日鱼卡片。"""

    id: str
    name: str
    rarity: str
    weight: float
    comment: str


RARITY_ORDER: tuple[str, ...] = ("常见", "少见", "稀有", "史诗", "传说", "神话")

FISH_CARDS: tuple[FishCard, ...] = (
    FishCard("hay_fish", "咸鱼", "常见", 60.0, "翻身？不存在的。"),
    FishCard("carp", "鲫鱼", "常见", 60.0, "一锅好汤的起点。"),
    FishCard("grass_carp", "草鱼", "常见", 60.0, "吃草长大的，很朴实。"),
    FishCard("koi_small", "鲤鱼", "常见", 60.0, "跃龙门名单里的落选者。"),
    FishCard("hairtail", "带鱼", "常见", 60.0, "随身带着尺子。"),
    FishCard("loach", "泥鳅", "常见", 60.0, "滑不溜手，抓不住。"),
    FishCard("salmon", "三文鱼", "少见", 24.0, "生着吃才是正解。"),
    FishCard("bass", "鲈鱼", "少见", 24.0, "水里的小提琴手。"),
    FishCard("saury", "秋刀鱼", "少见", 24.0, "秋天限定，过季不候。"),
    FishCard("flounder", "比目鱼", "少见", 24.0, "两只眼睛挤在同一侧。"),
    FishCard("goldfish", "金鱼", "少见", 24.0, "七秒记性，八秒热情。"),
    FishCard("koi", "锦鲤", "少见", 24.0, "转发这条锦鲤，但这条还没转发你。"),
    FishCard("arowana", "金龙鱼", "稀有", 8.0, "玄学级家电器材。"),
    FishCard("peacock_fish", "孔雀鱼", "稀有", 8.0, "尾巴开成了一朵花。"),
    FishCard("bluefin", "蓝鳍金枪鱼", "稀有", 8.0, "海里的跑车。"),
    FishCard("eel", "电鳗", "稀有", 8.0, "自带发电机，别乱摸。"),
    FishCard("anglerfish", "鮟鱇鱼", "稀有", 8.0, "头顶挂着一盏小灯。"),
    FishCard("clownfish", "小丑鱼", "稀有", 8.0, "穿条纹的演员。"),
    FishCard("whale_shark", "鲸鲨", "史诗", 2.5, "身上落满了星星。"),
    FishCard("sailfish", "旗鱼", "史诗", 2.5, "背鳍是一面帆。"),
    FishCard("coelacanth", "腔棘鱼", "史诗", 2.5, "以为你早就灭绝了。"),
    FishCard("oarfish", "皇带鱼", "史诗", 2.5, "深海来的传说本身。"),
    FishCard("kun", "鲲", "传说", 0.6, "从《逍遥游》里出来遛弯的。"),
    FishCard("leviathan", "利维坦", "传说", 0.6, "光名字就很吓鱼。"),
    FishCard("ichthyosaur", "鱼龙", "传说", 0.6, "远古海洋的霸主。"),
    FishCard("schrodinger", "薛定谔的鱼", "神话", 0.15, "不打开冰箱，说不好它在不在。"),
    FishCard("time_traveler", "时空穿梭鱼", "神话", 0.15, "明天钓上来，昨天才放生。"),
    FishCard("your_fish", "你的鱼", "神话", 0.15, "这条鱼，就是今天正在看它的你。"),
)

FISH_BY_ID: dict[str, FishCard] = {card.id: card for card in FISH_CARDS}


def build_play_guide(*, soup_enabled: bool = True, daily_enabled: bool = True) -> str:
    """拼出注入 system prompt 的静态玩法教程；只依赖开关，不随对话轮次变化。"""
    if not soup_enabled and not daily_enabled:
        return ""
    lines: list[str] = [
        "<PLAY_GUIDE>",
        "你可以在合适的时候使用以下聊天玩法工具；没调用工具就不要假装得到了结果。",
    ]
    if soup_enabled:
        lines.append(
            "· 海龟汤（情境推理）：有人想玩海龟汤、猜谜、要你出题时，调用 soup_start 开局并担任主持人。"
            "主持时只回答「是」「不是」「无关」或「是也不是」，可附极简要的说明，不要主动说出汤底；"
            "有人贴近真相时调用 soup_end（outcome=solved）再公布汤底；"
            "有人放弃或索要答案时用 outcome=reveal；明确不玩了用 outcome=cancel。"
            "汤面、汤底与提示只在工具返回值里，记不清时调用 soup_status 回查。"
        )
    if daily_enabled:
        lines.append(
            "· 今日鱼：有人问起今日鱼、今日运势、图鉴或收集情况时，调用 daily_fish。"
            "view=today 看当前发言者今天的鱼（首次调用时开出当天的一条，每人每天一条，重复调用结果不变）；"
            "view=collection 看按稀有度分组的图鉴。"
            "重复抽到同一条会累积 EX 等级，连续重复到保底后下一次必出未收集的那条。"
        )
    lines.append("</PLAY_GUIDE>")
    return "\n".join(lines)
