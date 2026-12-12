"""MEOMEO 本地动作库。

动作库只服务于“下一次生成视频时要使用的提示词”。
它与 ``mapping_config.json`` 和 Shimeji 已安装动作完全分离：
用户删除一个动作模板时，不会删除任何已经做好的桌宠动作或图片帧。
"""

from __future__ import annotations

import copy
import json
import re
import uuid
from pathlib import Path
from typing import Any


ACTION_LIBRARY_VERSION = 1
LEGACY_CAT_ACTIONS_RESTORED_KEY = "legacy_cat_actions_restored"
VALID_SPECIES = {"cat", "dog", "other"}
SAFE_ACTION_ID = re.compile(r"^[a-z0-9_-]{1,40}$")
MAX_NAME_LENGTH = 32
MAX_IMAGE_PROMPT_LENGTH = 1200
MAX_VIDEO_PROMPT_LENGTH = 2400


def _action(
    action_id: str,
    species: str,
    name_zh: str,
    name_en: str,
    image_zh: str,
    video_zh: str,
    image_en: str,
    video_en: str,
) -> dict[str, str]:
    return {
        "id": action_id,
        "species": species,
        "name_zh": name_zh,
        "name_en": name_en,
        "image_prompt_zh": image_zh,
        "video_prompt_zh": video_zh,
        "image_prompt_en": image_en,
        "video_prompt_en": video_en,
    }


def _legacy_cat_action(action_id: str, name: str, image_zh: str, video_zh: str) -> dict[str, str]:
    """保留苗苗旧版猫动作的原始中文设计。

    旧版的 28 个猫动作是用户长期打磨的独立创意。新版动作库上线时只
    迁入了一部分，导致它们在“生成动作”下拉框中不见了；这里把漏掉的
    项目作为一次性迁移数据补回。英文界面仍可直接把中文提示词交给模型，
    避免翻译改写原始动作含义。
    """
    return _action(action_id, "cat", name, name, image_zh, video_zh, image_zh, video_zh)


# 猫和狗是两套独立动作。每条提示词只描述一个小动作，避免视频模型混入多余动作，
# 并明确静止镜头、完整身体和可循环收尾，便于后续切帧做桌宠。
DEFAULT_ACTIONS: tuple[dict[str, str], ...] = (
    _action(
        "cat_breathe",
        "cat",
        "呼吸眨眼",
        "Breathe & Blink",
        "{pet}端正坐在纯白背景中央，全身、耳朵和尾巴清楚可见，安静看向镜头。",
        "固定相机。{pet}保持原地坐姿，胸腹随呼吸轻微起伏，缓慢自然眨眼，耳朵偶尔轻动，最后回到最初坐姿。",
        "The {pet} sits centered on a plain white background with its full body, ears, and tail visible, calmly facing the camera.",
        "Fixed camera. The {pet} stays seated in place, breathes gently, blinks naturally, gives an occasional ear twitch, and returns to the starting pose.",
    ),
    _action(
        "cat_look_around",
        "cat",
        "左看右看",
        "Look Around",
        "{pet}端正坐在纯白背景中央，身体不偏移，头部朝向前方。",
        "固定相机。{pet}先慢慢看向左侧，停顿一下，再看向右侧；只有头、耳朵和尾巴有细微动作，身体保持坐稳并回到正前方。",
        "The {pet} sits centered on a plain white background with its body still and head facing forward.",
        "Fixed camera. The {pet} slowly looks left, pauses, then looks right. Only the head, ears, and tail move subtly; the body stays seated and returns to facing forward.",
    ),
    _action(
        "cat_nap",
        "cat",
        "趴下打盹",
        "Take a Cat Nap",
        "{pet}胸腹贴地趴下，下巴轻放在前爪上，完整身体位于纯白背景中央，眼睛微闭。",
        "固定相机。{pet}慢慢闭眼打盹，身体随平缓呼吸轻微起伏，耳朵偶尔轻弹，始终保持原地趴卧姿势。",
        "The {pet} lies chest-down with its chin lightly on its front paws, full body centered on a plain white background and eyes half closed.",
        "Fixed camera. The {pet} slowly naps with gentle breathing and an occasional ear twitch, keeping the same relaxed lying pose.",
    ),
    _action(
        "cat_stretch",
        "cat",
        "猫咪伸懒腰",
        "Cat Stretch",
        "{pet}四脚着地，前半身自然压低，前爪向前伸展，后半身微微抬高，身体完整可见。",
        "固定相机。{pet}做一次缓慢自然的伸懒腰：前爪向前伸、背部舒展、尾巴放松，随后回到最初稳定站姿。",
        "The {pet} stands on all fours with its front body naturally lowered, front paws extended, hips slightly raised, and full body visible.",
        "Fixed camera. The {pet} performs one slow natural stretch: reaches its front paws forward, lengthens its back, keeps the tail relaxed, then returns to the original steady stance.",
    ),
    _action(
        "cat_groom_paw",
        "cat",
        "舔爪洗脸",
        "Groom a Paw",
        "{pet}端正坐着，一只前爪轻抬靠近嘴边，另一只前爪稳稳支撑身体。",
        "固定相机。{pet}轻轻舔舐抬起的前爪两三下，再用前爪慢慢擦过一侧脸颊，随后把爪子放回原位并坐好。",
        "The {pet} sits upright with one front paw gently raised near its mouth while the other paw supports the body.",
        "Fixed camera. The {pet} gently licks the raised paw two or three times, slowly wipes one cheek with it, then puts the paw down and returns to a neat sit.",
    ),
    _action(
        "cat_knead",
        "cat",
        "猫咪踩奶",
        "Cat Kneading",
        "{pet}趴在纯白背景的柔软小垫子上，两只前爪放在身前，身体完整可见。",
        "固定相机。{pet}闭着眼，用两只前爪有节奏地交替轻压小垫子，肩膀随动作轻微起伏，尾巴放松，动作首尾自然衔接。",
        "The {pet} lies on a small soft cushion against a plain white background with both front paws in front and the full body visible.",
        "Fixed camera. With eyes gently closed, the {pet} rhythmically presses the cushion with alternating front paws. The shoulders move slightly, the tail stays relaxed, and the motion loops naturally.",
    ),
    _action(
        "cat_loaf",
        "cat",
        "猫咪揣手",
        "Cat Loaf",
        "{pet}把四肢收在身体下方，呈圆润揣手姿势，完整身体位于纯白背景中央。",
        "固定相机。{pet}保持揣手姿势，只做平缓呼吸、自然眨眼和一次细微耳朵转动，动作克制并回到起始状态。",
        "The {pet} tucks all legs under its body in a rounded loaf pose, full body centered on a plain white background.",
        "Fixed camera. The {pet} holds the loaf pose with only calm breathing, natural blinking, and one subtle ear turn, then returns to the starting state.",
    ),
    _action(
        "cat_screen_rub",
        "cat",
        "蹭屏幕",
        "Rub the Screen",
        "{pet}站在纯白背景中央偏下方，头部轻轻偏向一侧，完整身体不被裁切。",
        "固定相机。{pet}用一侧脸颊和下巴轻轻向前蹭一下画面边缘，再抬头看向镜头；不要出现人手、道具或新动物。",
        "The {pet} stands in the lower center on a plain white background with its head slightly turned and full body uncropped.",
        "Fixed camera. The {pet} gently rubs one cheek and its chin forward against the screen edge once, then looks up at the camera. Do not add hands, props, or other animals.",
    ),
    _action(
        "cat_walk",
        "cat",
        "猫咪原地漫步",
        "Cat Walk in Place",
        "{pet}以完整侧面四脚站立，背线自然，身体完整位于纯白背景中央。",
        "固定相机。{pet}以自然猫步在原地缓慢行走，四脚协调交替，尾巴轻摆，身体中心不左右位移，最后回到最初站姿。",
        "The {pet} stands in a full side view on all fours with a natural back line, body fully centered on a plain white background.",
        "Fixed camera. The {pet} walks slowly in place with a natural feline gait, coordinated paws, and a gently moving tail. Keep the body centered and return to the starting stance.",
    ),
    _action(
        "dog_breathe",
        "dog",
        "安静呼吸",
        "Calm Breathing",
        "狗狗自然坐在后腿上，前腿直立支撑，完整身体、耳朵和尾巴位于纯白背景中央，嘴巴放松闭合。",
        "固定相机。狗狗保持稳定坐姿，胸口随呼吸轻微起伏，自然眨眼，耳朵偶尔朝声音方向转动，最后回到最初坐姿。",
        "The dog sits naturally on its haunches with straight front legs, full body, ears, and tail centered on a plain white background, mouth relaxed and closed.",
        "Fixed camera. The dog holds a steady sit with gentle chest breathing, natural blinking, and occasional ear turns toward a sound, then returns to the starting pose.",
    ),
    _action(
        "dog_sniff",
        "dog",
        "低头嗅闻",
        "Explore by Sniffing",
        "狗狗四脚稳稳站立，头部自然低下，鼻尖接近地面，完整侧身位于纯白背景中央。",
        "固定相机。狗狗用鼻子沿地面轻轻左右嗅闻，缓慢迈两三小步，耳朵随注意方向转动；身体不离开画面，最后回到起始站位。",
        "The dog stands firmly on all fours in full side view, with its head naturally lowered and nose close to the ground, centered on a plain white background.",
        "Fixed camera. The dog gently sniffs left and right along the ground and takes two or three slow small steps, turning its ears toward points of interest. Keep it in frame and return to the starting stance.",
    ),
    _action(
        "dog_head_tilt",
        "dog",
        "歪头倾听",
        "Head Tilt & Listen",
        "狗狗端正坐在纯白背景中央，鼻尖朝向镜头，两只耳朵和完整上半身清楚可见。",
        "固定相机。狗狗像听到熟悉声音一样先转动耳朵，再把头自然歪向一侧，停顿后回到正中；身体保持稳定，不做夸张表情。",
        "The dog sits upright centered on a plain white background, nose toward the camera, with both ears and its full upper body clearly visible.",
        "Fixed camera. As if hearing a familiar sound, the dog turns its ears first, naturally tilts its head to one side, pauses, then returns to center. Keep the body steady and avoid exaggerated expressions.",
    ),
    _action(
        "dog_relaxed_tail_wag",
        "dog",
        "平静摇尾巴",
        "Relaxed Tail Wag",
        "狗狗四脚自然站立，完整身体和尾巴位于纯白背景中央，表情放松，耳朵保持自然位置。",
        "固定相机。狗狗以平缓、左右均匀的节奏轻轻摇尾巴，身体只微微跟随；保持放松站姿，最后回到最初尾巴位置。",
        "The dog stands naturally on all fours with its full body and tail centered on a plain white background, relaxed expression and ears in a natural position.",
        "Fixed camera. The dog gently wags its tail at a calm, even side-to-side rhythm, with only a slight body response. Keep the relaxed stance and return the tail to its starting position.",
    ),
    _action(
        "dog_play_bow",
        "dog",
        "邀请玩耍",
        "Play Bow",
        "狗狗四脚着地，前腿向前伸直、胸口自然降低、臀部抬高，尾巴完整可见，身体位于纯白背景中央。",
        "固定相机。狗狗完成一次自然的玩耍邀请姿势：前腿轻轻踏地，尾巴放松摇动，然后抬起身体并回到最初站姿；动作友好克制。",
        "The dog stands on all fours centered on a plain white background, with straight front legs extended forward, chest naturally lowered, hips raised, and full tail visible.",
        "Fixed camera. The dog performs one natural play bow: lightly paws the ground with its front feet, gives a relaxed tail wag, rises, and returns to the starting stance. Keep the motion friendly and restrained.",
    ),
    _action(
        "dog_shake_off",
        "dog",
        "抖抖毛发",
        "Shake Off",
        "狗狗四脚稳稳站立，全身完整位于纯白背景中央，头部朝向前方，地面干净无道具。",
        "固定相机。狗狗从头部开始快速但自然地抖一次身体，毛发和耳朵随之摆动，四脚始终站稳，结束后恢复端正站姿。",
        "The dog stands firmly on all fours with its full body centered on a plain white background, head facing forward and a clean floor without props.",
        "Fixed camera. The dog gives one quick but natural whole-body shake starting at the head; coat and ears move with it while all four paws remain planted, then it returns to a steady stance.",
    ),
    _action(
        "dog_stretch",
        "dog",
        "前爪伸展",
        "Front-Paw Stretch",
        "狗狗四脚着地，前腿向前伸直、胸口降低、臀部自然抬高，身体完整位于纯白背景中央。",
        "固定相机。狗狗做一次舒展身体的前爪伸展，背部拉长，随后向前迈半步拉伸后腿，最后恢复自然四脚站姿。",
        "The dog stands on all fours with front legs extended forward, chest lowered, hips naturally raised, and full body centered on a plain white background.",
        "Fixed camera. The dog performs one front-paw stretch that lengthens the back, then steps half a pace forward to stretch the hind legs and returns to a natural four-paw stance.",
    ),
    _action(
        "dog_toy_offer",
        "dog",
        "叼玩具示意",
        "Offer a Toy",
        "狗狗面向镜头站立，嘴里轻轻叼着一个小布球或软玩具，完整身体和尾巴位于纯白背景中央。",
        "固定相机。狗狗叼着自己的小玩具向前迈两步，在画面中央轻放下玩具，然后后退半步、抬头等待；不要出现人手或额外动物。",
        "The dog faces the camera holding a small soft ball or toy gently in its mouth, with full body and tail centered on a plain white background.",
        "Fixed camera. The dog takes two small steps forward with its own toy, gently places it in the center, steps back half a pace, and looks up expectantly. Do not add hands or other animals.",
    ),
    _action(
        "dog_rest",
        "dog",
        "趴卧休息",
        "Rest on Paws",
        "狗狗胸腹贴地趴卧，下巴自然放在两只前爪之间，完整身体位于纯白背景中央，神情放松。",
        "固定相机。狗狗安静趴卧，胸口随平缓呼吸起伏，偶尔眨眼或轻动一只耳朵，始终保持放松并回到起始姿势。",
        "The dog lies chest-down with its chin naturally between both front paws, full body centered on a plain white background with a relaxed expression.",
        "Fixed camera. The dog rests quietly with gentle chest breathing, an occasional blink or one small ear twitch, keeps the relaxed pose, and returns to the starting state.",
    ),
    _action(
        "dog_walk",
        "dog",
        "狗狗原地漫步",
        "Dog Walk in Place",
        "狗狗以完整侧面四脚站立，背线自然，头部朝向前方，身体完整位于纯白背景中央。",
        "固定相机。狗狗以自然犬类步态在原地慢走，对角腿协调交替，背部轻微起伏，尾巴自然放松，身体中心不左右位移。",
        "The dog stands in full side view on all fours with a natural back line and head facing forward, full body centered on a plain white background.",
        "Fixed camera. The dog walks slowly in place with a natural canine gait and coordinated diagonal legs, subtle back movement, and a relaxed tail. Keep the body centered without side-to-side travel.",
    ),
    _action(
        "other_breathe",
        "other",
        "安静呼吸",
        "Breathe & Blink",
        "{pet}在纯白背景中央保持自然、完整的安静姿势，外观清楚可见。",
        "固定相机。{pet}保持原地姿势，做轻微自然呼吸和眨眼或小幅度观察动作，首尾回到同一姿势。",
        "The {pet} holds a natural, complete, calm pose centered on a plain white background with its appearance clearly visible.",
        "Fixed camera. The {pet} stays in place with gentle natural breathing and blinking or a small observing movement, returning to the same starting pose.",
    ),
    _action(
        "other_look",
        "other",
        "好奇张望",
        "Curious Look",
        "{pet}完整位于纯白背景中央，面向前方，姿势稳定。",
        "固定相机。{pet}轻轻转向一侧观察，停顿后回到前方；保持身体稳定，不添加道具、文字或其他动物。",
        "The {pet} is fully visible, centered on a plain white background, facing forward in a stable pose.",
        "Fixed camera. The {pet} gently turns to observe one side, pauses, then returns to facing forward. Keep the body stable and do not add props, text, or other animals.",
    ),
    _action(
        "other_rest",
        "other",
        "原地休息",
        "Rest in Place",
        "{pet}在纯白背景中央保持舒适、完整的休息姿势。",
        "固定相机。{pet}原地放松休息，只保留自然呼吸和极轻微的头部或耳朵动作，首尾姿势一致。",
        "The {pet} holds a comfortable, complete resting pose centered on a plain white background.",
        "Fixed camera. The {pet} rests in place with only natural breathing and a very small head or ear movement, ending in the same pose it began.",
    ),
)


# 这些动作来自《苗苗桌宠动作规划与生视频提示词.md》的原始 1--28 号设计。
# 现有的 9 个简洁动作保留不动；这里只补回此前漏迁的 20 个独立动作。
LEGACY_CAT_ACTIONS: tuple[dict[str, str], ...] = (
    _legacy_cat_action("cat_side_groom", "侧身舔毛", "猫咪呈全身侧坐姿，脊背微微弯曲，低下头凑近自己的后背和大腿，尾巴软软地摊在地上。", "猫咪弯下腰和脖子，用舌头一下一下非常专注地舔舐和梳理自己后背以及大腿侧面的毛发，尾巴在地上微卷。"),
    _legacy_cat_action("cat_yawn_stretch", "打哈欠伸懒腰", "猫咪前半身尽量向前平伸贴地，后半身和臀部高高崛起拉伸，后腿伸直，呈伸懒腰姿态。", "猫咪保持拉伸姿势伸完懒腰后，收回身体坐正，张大嘴巴打了一个舒适的哈欠，闭眼并露出小舌头。"),
    _legacy_cat_action("cat_leg_groom", "弹贝斯", "猫咪呈全身坐姿，身体重心稍微向一侧倾斜，用前爪支地，一只后腿竖得极高直冲上方，脚掌朝上。", "猫咪低头张嘴，非常专注地用舌头舔舐这只高高举起的后腿的大腿内侧和根部毛发。"),
    _legacy_cat_action("cat_face_cover_sleep", "捂脸睡", "猫咪呈四脚朝天仰卧的松弛状态（微弯C型），两只前爪自然地卷缩搭在面部和眼睛上方。", "猫咪保持捂脸睡的姿势，肚子随着平缓的呼吸有规律地轻轻起伏，尾巴软软摊开。"),
    _legacy_cat_action("cat_bury", "埋粑粑", "猫咪转过身背对镜头，身体微蹲，撅着屁股，一只前爪伸出准备刨地。", "猫咪用一侧前爪朝自己身体方向反复刨土，左右交替进行，刨完后，回过头用鼻子凑近刨地处闻一闻。"),
    _legacy_cat_action("cat_box", "钻纸箱", "猫咪端坐在一个开口朝上、高度偏矮的浅牛皮纸箱内部，从上方露出整颗脑袋、前胸和并拢的两只前肢。", "纸箱和背景保持完全静止，猫咪乖巧地坐在纸箱里看着镜头，小脑袋平缓地向左侧歪一下，接着向右侧偏一下观察。"),
    _legacy_cat_action("cat_scruff_carry", "被拎脖子移动", "猫咪呈现悬空被拎起的状态，后脖颈的皮被提着悬挂在半空，四肢自然向内收拢蜷缩，身体放松垂挂，尾巴微卷。", "猫咪悬挂在半空中，身体随着被拎起移动的动作在空中缓缓地、小幅度左右摇晃晃荡，大眼睛滴溜溜转，爪子偶尔动一下。"),
    _legacy_cat_action("cat_creep", "潜行", "猫咪将身体和腹部压得极低，贴近地面，四肢低矮微弯，尾巴低垂，眼神死死锁定前方。", "保持相机完全静止。猫咪以跑步机方式在原地以极低矮匍匐的姿态缓慢挪动潜行，身体中心在水平方向不发生位移。"),
    _legacy_cat_action("cat_zoomies", "突然疯跑", "猫咪侧身站立，肌肉紧绷，眼神兴奋，做出准备向前冲刺的跑姿。", "猫咪在画面中兴奋地左右跑酷冲刺，快速抓地停下并折返奔跑，动作极其敏捷。"),
    _legacy_cat_action("cat_peek", "暗中观察", "画面底边缘露出一颗猫咪的小脑袋，两只竖立的耳朵，一双圆滚滚的大眼睛好奇地看向上方，身体隐藏在底边缘下方。", "猫咪保持藏匿状态，耳朵不时抖动，一双大眼睛好奇地左右转动张望，偶尔把头往下缩一下又探上来。"),
    _legacy_cat_action("cat_wiggle", "扭屁股", "猫咪前半身和前脚完全趴平紧贴地面，后半身和臀部崛起抬高，后腿蓄力，眼神死死锁定前方。", "猫咪保持前半身贴地，只有后半身和臀部在地面上高频地左右扭动晃动（捕猎蓄力），尾巴尖轻轻抽动。"),
    _legacy_cat_action("cat_sniff_camera", "闻镜头", "猫咪的面部和粉嫩的鼻子贴近镜头正前方，大眼睛睁圆直视前方。", "猫咪探出鼻子靠近镜头闻嗅，鼻子快速收缩耸动，胡须抖动，口部保持闭合，最后歪头轻轻打个喷嚏。"),
    _legacy_cat_action("cat_keyboard", "敲键盘", "猫咪全身坐在地上，前半身立起，身前放着一块玩具小键盘，两只前爪抬起悬在键盘上方。", "猫咪立起上半身，两只前爪快速、交替拍打着身前的键盘按键，表情神气专注。"),
    _legacy_cat_action("cat_think", "歪头沉思", "猫咪呈全身坐姿，端正地坐在白底中央，小脑袋歪向一侧，眼神严肃。", "猫咪保持坐姿，小脑袋向右侧倾斜歪着，眼神专注地盯着前方陷入沉思，耳朵偶尔轻轻抖动。"),
    _legacy_cat_action("cat_roll", "打滚", "猫咪四脚朝天平躺在地上，露出毛茸茸的大肚皮，四肢自然弯曲蜷缩。", "猫咪在地上欢快地左右翻滚，四只小爪子在空中开心地挥舞撒娇。"),
    _legacy_cat_action("cat_meow", "喵喵叫", "猫咪端正坐在地上，小脑袋微微仰起，眼睛看着上方，嘴巴微闭。", "猫咪微微仰脸，小嘴巴一张一合地发出喵喵叫声，神态娇憨，耳朵跟着声音轻轻抖动。"),
    _legacy_cat_action("cat_gift_toy", "送玩具", "猫咪侧面或半侧面站立，嘴里横向叼着一个插着长羽毛的直径极小的小彩球。", "猫咪叼着小彩球朝镜头走来，在画面中央停下并松口将球放在地上，随后端正坐下，抬头期待地看着镜头。"),
    _legacy_cat_action("cat_angry_back", "赌气背对", "猫咪完全背对镜头坐着（背面视角），只能看到圆滚滚的背部和后脑勺，尾巴盘绕在身后。", "猫咪保持背对姿势完全不动，只有长长的尾巴平铺在身后的地面上，慢节奏地、一下一下用力左右拍打扫动。"),
    _legacy_cat_action("cat_sleep", "摆烂大睡", "猫咪整个身躯完全侧躺在地上，身体蜷缩成球状，双眼紧闭。", "猫咪侧卧沉睡，肚子随着平缓的呼吸起伏，尾巴软软地摊开，四肢放松一动不动。"),
    _legacy_cat_action("cat_wall_climb", "侧边爬墙", "猫咪侧贴在竖直表面上，身体呈垂直攀爬状态，前爪向上抓握，后腿蹬着下方。", "猫咪在竖直白色表面上垂直向上爬行，前爪向上交替抓握拉起身体，后腿交替向上蹬步，尾巴微摆。"),
)


class ActionLibraryError(ValueError):
    """动作库文件或提交内容不符合要求。"""


class ActionLibrary:
    def __init__(self, path: Path) -> None:
        self.path = path

    def list_actions(self) -> list[dict[str, str]]:
        return copy.deepcopy(self._load_document()["actions"])

    def create(self, payload: dict[str, Any]) -> dict[str, str]:
        document = self._load_document()
        action = self._normalise_payload(payload)
        action["id"] = self._new_id(action["species"], document["actions"])
        document["actions"].append(action)
        self._write_document(document)
        return copy.deepcopy(action)

    def update(self, action_id: str, payload: dict[str, Any]) -> dict[str, str]:
        if not SAFE_ACTION_ID.fullmatch(action_id):
            raise ActionLibraryError("动作编号不合法。")
        document = self._load_document()
        for index, existing in enumerate(document["actions"]):
            if existing["id"] != action_id:
                continue
            action = self._normalise_payload(payload, existing)
            action["id"] = action_id
            document["actions"][index] = action
            self._write_document(document)
            return copy.deepcopy(action)
        raise KeyError(action_id)

    def delete(self, action_id: str) -> None:
        if not SAFE_ACTION_ID.fullmatch(action_id):
            raise ActionLibraryError("动作编号不合法。")
        document = self._load_document()
        remaining = [item for item in document["actions"] if item["id"] != action_id]
        if len(remaining) == len(document["actions"]):
            raise KeyError(action_id)
        document["actions"] = remaining
        self._write_document(document)

    def _load_document(self) -> dict[str, list[dict[str, str]] | int]:
        if not self.path.exists():
            document: dict[str, list[dict[str, str]] | int] = {
                "version": ACTION_LIBRARY_VERSION,
                LEGACY_CAT_ACTIONS_RESTORED_KEY: True,
                "actions": [copy.deepcopy(item) for item in (*DEFAULT_ACTIONS, *LEGACY_CAT_ACTIONS)],
            }
            self._write_document(document)
            return document
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ActionLibraryError("动作库文件无法读取，请先保留原文件并查看日志。") from exc
        if not isinstance(raw, dict) or raw.get("version") != ACTION_LIBRARY_VERSION or not isinstance(raw.get("actions"), list):
            raise ActionLibraryError("动作库文件格式不正确，请先保留原文件并查看日志。")
        actions: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in raw["actions"]:
            if not isinstance(item, dict):
                raise ActionLibraryError("动作库中存在无法识别的动作。")
            normalised = self._normalise_saved_item(item)
            if normalised["id"] in seen:
                raise ActionLibraryError("动作库中存在重复的动作编号。")
            seen.add(normalised["id"])
            actions.append(normalised)

        # 新版界面刚上线时写出的 V1 动作库漏迁了旧猫动作。使用一个兼容字段
        # 完成一次性补回：旧版本地服务会忽略这个字段，新版也不会在用户删除后复活。
        if not raw.get(LEGACY_CAT_ACTIONS_RESTORED_KEY):
            for legacy in LEGACY_CAT_ACTIONS:
                if legacy["id"] not in seen:
                    actions.append(copy.deepcopy(legacy))
                    seen.add(legacy["id"])
            migrated = {
                "version": ACTION_LIBRARY_VERSION,
                LEGACY_CAT_ACTIONS_RESTORED_KEY: True,
                "actions": actions,
            }
            self._write_document(migrated)
            return migrated
        # 保留迁移标记。否则用户删掉一个旧动作后，下一次写入会丢失标记，
        # 被误判成旧库并把已删除的动作重新补回来。
        return {
            "version": ACTION_LIBRARY_VERSION,
            LEGACY_CAT_ACTIONS_RESTORED_KEY: True,
            "actions": actions,
        }

    def _normalise_saved_item(self, item: dict[str, Any]) -> dict[str, str]:
        action_id = str(item.get("id", "")).strip()
        if not SAFE_ACTION_ID.fullmatch(action_id):
            raise ActionLibraryError("动作库中存在不合法的动作编号。")
        source = dict(item)
        source.update({
            "language": "zh",
            "name": item.get("name_zh"),
            "image_prompt": item.get("image_prompt_zh"),
            "video_prompt": item.get("video_prompt_zh"),
        })
        return self._normalise_payload(source, item) | {"id": action_id}

    def _normalise_payload(self, payload: dict[str, Any], existing: dict[str, str] | None = None) -> dict[str, str]:
        if not isinstance(payload, dict):
            raise ActionLibraryError("动作内容不正确。")
        species = str(payload.get("species", existing.get("species") if existing else "")).strip().lower()
        if species not in VALID_SPECIES:
            raise ActionLibraryError("请选择猫咪、狗狗或其他宠物。")
        language = str(payload.get("language", "zh")).strip().lower()
        if language not in {"zh", "en"}:
            language = "zh"

        current_name = self._clean_required(payload.get("name"), "请填写动作名称。", MAX_NAME_LENGTH)
        image_prompt = self._clean_optional(payload.get("image_prompt"), MAX_IMAGE_PROMPT_LENGTH)
        video_prompt = self._clean_required(payload.get("video_prompt"), "请填写动作过程提示词。", MAX_VIDEO_PROMPT_LENGTH)

        result = dict(existing or {})
        result["species"] = species
        name_key = f"name_{language}"
        image_key = f"image_prompt_{language}"
        video_key = f"video_prompt_{language}"
        other_language = "en" if language == "zh" else "zh"
        result[name_key] = current_name
        result[image_key] = image_prompt
        result[video_key] = video_prompt
        # 新建动作没有另一种语言文案时，保留用户的原文；提示词本身可以直接被厂家模型使用。
        result.setdefault(f"name_{other_language}", current_name)
        result.setdefault(f"image_prompt_{other_language}", image_prompt)
        result.setdefault(f"video_prompt_{other_language}", video_prompt)
        return {
            "id": str(result.get("id", "")),
            "species": species,
            "name_zh": str(result["name_zh"]),
            "name_en": str(result["name_en"]),
            "image_prompt_zh": str(result["image_prompt_zh"]),
            "video_prompt_zh": str(result["video_prompt_zh"]),
            "image_prompt_en": str(result["image_prompt_en"]),
            "video_prompt_en": str(result["video_prompt_en"]),
        }

    @staticmethod
    def _clean_required(value: Any, error: str, maximum: int) -> str:
        text = str(value or "").strip()
        if not text:
            raise ActionLibraryError(error)
        if len(text) > maximum:
            raise ActionLibraryError(f"内容过长，最多 {maximum} 个字符。")
        if "\x00" in text:
            raise ActionLibraryError("内容中不能包含空字符。")
        return text

    @staticmethod
    def _clean_optional(value: Any, maximum: int) -> str:
        text = str(value or "").strip()
        if len(text) > maximum:
            raise ActionLibraryError(f"内容过长，最多 {maximum} 个字符。")
        if "\x00" in text:
            raise ActionLibraryError("内容中不能包含空字符。")
        return text

    @staticmethod
    def _new_id(species: str, actions: list[dict[str, str]]) -> str:
        used = {item["id"] for item in actions}
        while True:
            action_id = f"user_{species}_{uuid.uuid4().hex[:8]}"
            if action_id not in used:
                return action_id

    def _write_document(self, document: dict[str, list[dict[str, str]] | int]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)
