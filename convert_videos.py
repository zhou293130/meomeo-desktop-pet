import os
import re
import cv2
import numpy as np
import shutil

# 配置路径
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO_DIR = os.path.join(BASE_DIR, "生成好的动作视频")
OUTPUT_ASSETS_DIR = os.path.join(BASE_DIR, "苗苗桌宠素材")
OUTPUT_SHIMEJI_DIR = os.path.join(BASE_DIR, "苗苗桌宠Shimeji", "img", "MiaoMiao")
CONF_DIR = os.path.join(OUTPUT_SHIMEJI_DIR, "conf")

# 确保文件夹存在
os.makedirs(OUTPUT_ASSETS_DIR, exist_ok=True)
os.makedirs(OUTPUT_SHIMEJI_DIR, exist_ok=True)
os.makedirs(CONF_DIR, exist_ok=True)

def extract_audio_from_mp4(mp4_path, wav_output_path):
    """
    使用 ffmpeg 从 mp4 视频中提取音频并转换为 16-bit PCM WAV 格式，供 Shimeji-ee 播放。
    """
    os.makedirs(os.path.dirname(wav_output_path), exist_ok=True)
    import subprocess
    cmd = f'ffmpeg -y -i "{mp4_path}" -vn -acodec pcm_s16le -ar 44100 -ac 2 "{wav_output_path}"'
    try:
        # 隐藏命令行窗口运行以防弹框，并吞掉日志
        startupinfo = None
        if os.name == 'nt':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            
        result = subprocess.run(cmd, shell=True, startupinfo=startupinfo, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode == 0 and os.path.exists(wav_output_path) and os.path.getsize(wav_output_path) > 1000:
            return True
        else:
            if os.path.exists(wav_output_path):
                os.remove(wav_output_path)
            return False
    except Exception as e:
        print(f"提取音频出错 {mp4_path}: {e}")
        if os.path.exists(wav_output_path):
            os.remove(wav_output_path)
        return False

def save_image(path, img):
    """
    使用内存缓冲区将图像写入文件，避开 Windows 下 OpenCV 中文路径无法写入的 Bug
    """
    success, im_buf = cv2.imencode(".png", img)
    if success:
        im_buf.tofile(path)
    return success

def load_image(path, flags=cv2.IMREAD_UNCHANGED):
    """
    使用内存缓冲区从文件读取图像，避开 Windows 下 OpenCV 中文路径无法读取的 Bug
    """
    if not os.path.exists(path):
        return None
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), flags)

def remove_background_and_crop_alpha(frame, T=175, feather_size=3, is_climb=False):
    """
    直接抠除亮白/浅灰背景（T=175，无连通域限制）并对边缘进行高斯羽化。
    如果 is_climb=True，在右侧区域（x >= 700）应用 HSV 饱和度/亮度掩码，以彻底抠除厚灰墙且不破坏橘猫本体。
    """
    h, w = frame.shape[:2]
    if is_climb:
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        # 左侧区域(x < 700)使用标准 BGR 过滤
        left_mask = (frame[:, :, 0] > T) & (frame[:, :, 1] > T) & (frame[:, :, 2] > T)
        # 右侧区域(x >= 700)包含灰墙，使用 HSV 饱和度 (S < 40) 和 亮度 (V > 140) 过滤
        right_mask = (hsv[:, :, 1] < 40) & (hsv[:, :, 2] > 140)
        
        background_mask = np.zeros((h, w), dtype=bool)
        background_mask[:, :700] = left_mask[:, :700]
        background_mask[:, 700:] = right_mask[:, 700:]
    else:
        background_mask = (frame[:, :, 0] > T) & (frame[:, :, 1] > T) & (frame[:, :, 2] > T)
    
    # 生成 Alpha 通道：背景为 0，猫咪为 255
    alpha = np.where(background_mask, 0, 255).astype(np.uint8)
    
    # 对 Alpha 通道进行轻微羽化（高斯模糊）以获得平滑边缘
    if feather_size > 0:
        alpha = cv2.GaussianBlur(alpha, (feather_size, feather_size), 0)
        
    # 合成 BGRA
    bgra = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
    bgra[:, :, 3] = alpha
    
    # 计算不透明区域坐标
    coords = np.argwhere(alpha > 0)
    return bgra, coords

def make_square_and_resize(img, target_size=256, padding_ratio=0.08):
    """
    将图像补齐为正方形并留白，底对齐，缩放至目标大小（256x256）
    """
    h, w = img.shape[:2]
    
    # 底部对齐的留白设计
    pad = int(max(h, w) * padding_ratio)
    side = max(h + 2 * pad, w + 2 * pad)
    square = np.zeros((side, side, 4), dtype=np.uint8)
    
    # 底部对齐：让猫咪的底端距离正方形底部刚好是 pad
    y_offset = side - h - pad
    # 水平方向居中
    x_offset = (side - w) // 2
    
    square[y_offset:y_offset+h, x_offset:x_offset+w] = img
    
    resized = cv2.resize(square, (target_size, target_size), interpolation=cv2.INTER_AREA)
    return resized

def process_video_to_frames(video_path, output_folder, target_frames_count=30, start_frame=0, end_frame=None, static_center=True, is_climb=False):
    """
    顺序读取视频，过滤掉被边缘截断的帧，使用固定尺寸和中心化裁剪（防止出界与缩放抖动），保存为透明 PNG 图片序列
    """
    cap = cv2.VideoCapture(video_path)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        print(f"无法读取视频: {video_path}")
        return []
        
    # 阶段 1：扫描所有帧，获取 mask 和坐标信息
    frames_data = []
    frame_idx = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_idx < start_frame:
            frame_idx += 1
            continue
        if end_frame is not None and frame_idx > end_frame:
            frame_idx += 1
            continue
        bgra, coords = remove_background_and_crop_alpha(frame, is_climb=is_climb)
        if coords.size > 0:
            y_min, x_min = coords.min(axis=0)
            y_max, x_max = coords.max(axis=0)
            h, w = frame.shape[:2]
            
            # 判断是否严重触碰边缘（留出 3 像素的容错）
            touches_left = (x_min <= 3)
            touches_right = (x_max >= w - 4)
            touches_top = (y_min <= 3)
            touches_bottom = (y_max >= h - 4)
            
            frames_data.append({
                "idx": frame_idx,
                "bgra": bgra,
                "y_min": y_min, "y_max": y_max,
                "x_min": x_min, "x_max": x_max,
                "width": x_max - x_min + 1,
                "height": y_max - y_min + 1,
                "touches_left": touches_left,
                "touches_right": touches_right,
                "touches_top": touches_top,
                "touches_bottom": touches_bottom
            })
        frame_idx += 1
    cap.release()
    
    if len(frames_data) == 0:
        print(f"无法检测到任何有效猫咪区域: {video_path}")
        return []
        
    # 阶段 2：筛选出完全在画面内（未截断）的帧
    # 优先只使用没有触碰左右边缘的帧，防止头部/尾部缺失
    valid_frames = [f for f in frames_data if not f["touches_left"] and not f["touches_right"]]
    
    # 容错：如果未截断的帧太少（少于 target_frames_count 帧），我们降低标准，允许轻微截断，以确保最终能提满指定的帧数，避免报错
    if len(valid_frames) < target_frames_count:
        max_width = max(f["width"] for f in frames_data)
        valid_frames = [f for f in frames_data if f["width"] > max_width * 0.45]
        
    # 再次容错：如果数量还是不够，直接使用所有扫描到的有效帧
    if len(valid_frames) < target_frames_count:
        valid_frames = frames_data
        
    # 阶段 3：计算固定裁剪尺寸（取最大宽高，外加 16 像素的 padding 以防边缘裁切）
    crop_w = max(f["width"] for f in valid_frames) + 16
    crop_h = max(f["height"] for f in valid_frames) + 16
    
    # 阶段 4：从有效帧中均匀采样指定数量的帧，强制生成 target_frames_count 帧，防止少于 30 帧的视频导致 XML 报错
    indices = np.linspace(0, len(valid_frames) - 1, target_frames_count, dtype=int)
    sampled_frames = [valid_frames[i] for i in indices]
    
    # 阶段 5：进行中心化裁剪、缩放并保存
    frames = []
    h_vid, w_vid = sampled_frames[0]["bgra"].shape[:2]
    
    # 如果启用静态居中，则使用所有采样帧中心的平均值，防止猫咪在原地打滚、舔爪或扫尾巴时身体左右滑动
    if static_center:
        cx_avg = int(np.mean([(f["x_min"] + f["x_max"]) // 2 for f in sampled_frames]))
        cy_avg = int(np.mean([(f["y_min"] + f["y_max"]) // 2 for f in sampled_frames]))
    
    for f_data in sampled_frames:
        bgra = f_data["bgra"]
        if static_center:
            cx = cx_avg
            cy = cy_avg
        else:
            cx = (f_data["x_min"] + f_data["x_max"]) // 2
            cy = (f_data["y_min"] + f_data["y_max"]) // 2
        
        # 计算裁剪区域（并处理边界越界问题，越界时需要补透明背景）
        x1 = cx - crop_w // 2
        x2 = x1 + crop_w
        y1 = cy - crop_h // 2
        y2 = y1 + crop_h
        
        # 创建一个完全透明的目标画布
        cropped = np.zeros((crop_h, crop_w, 4), dtype=np.uint8)
        
        # 计算原图与目标画布的重叠坐标
        src_x1 = max(0, x1)
        src_x2 = min(w_vid, x2)
        src_y1 = max(0, y1)
        src_y2 = min(h_vid, y2)
        
        dst_x1 = src_x1 - x1
        dst_x2 = dst_x1 + (src_x2 - src_x1)
        dst_y1 = src_y1 - y1
        dst_y2 = dst_y1 + (src_y2 - src_y1)
        
        if (src_x2 > src_x1) and (src_y2 > src_y1):
            cropped[dst_y1:dst_y2, dst_x1:dst_x2] = bgra[src_y1:src_y2, src_x1:src_x2]
            
        # 调整为 256x256 底部对齐的方图
        final_frame = make_square_and_resize(cropped, target_size=256)
        
        # 水平翻转图像，使猫咪默认朝左，符合 Shimeji 对默认朝向的预期
        final_frame = cv2.flip(final_frame, 1)
        
        frames.append(final_frame)
        
    # 保存至资产目录
    os.makedirs(output_folder, exist_ok=True)
    for i, frame in enumerate(frames):
        save_image(os.path.join(output_folder, f"frame_{i}.png"), frame)
        
    return frames

def rotate_image(img, angle):
    """
    旋转图像（支持 90, 180, 270 度旋转，用于墙壁和天花板攀爬帧的自动生成）
    """
    if angle == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    elif angle == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    elif angle == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img

def update_properties_translations(action_map):
    """
    动态更新 behaviornames_zh_CN.properties 和 user-behaviornames.properties，
    确保所有版本化自定义动作（如 13_02、26_02）在右键菜单中均能显示为对应的中文名称，避免显示英文/键值
    """
    conf_dir = os.path.join(BASE_DIR, "苗苗桌宠Shimeji", "conf")
    prop_files = ["behaviornames_zh_CN.properties", "user-behaviornames.properties"]
    
    for filename in prop_files:
        path = os.path.join(conf_dir, filename)
        if not os.path.exists(path):
            print(f"警告：未找到属性翻译文件: {path}")
            continue
            
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
            
        lines = content.splitlines()
        existing_keys = {}
        for line in lines:
            if '=' in line and not line.strip().startswith('#'):
                k, v = line.split('=', 1)
                existing_keys[k.strip()] = v.strip()
                
        new_lines = []
        modified = False
        for action_id, info in action_map.items():
            # 排除待机、背包、漫步、潜行、奔跑等内置状态，它们不作为右键菜单的独立随机地面动作
            if info["idx_base"] in ["01", "14", "15", "16", "17"]:
                continue
            key = f"MiaoMiao_Behavior_{action_id}"
            if key not in existing_keys:
                name = info["name"]
                suffix = info["suffix"]
                disp_name = f"{name}-{suffix}" if suffix else name
                new_lines.append(f"{key}={disp_name}")
                modified = True
                
        if modified:
            print(f"正在向 {filename} 自动写入 {len(new_lines)} 个新动作翻译...")
            if not content.endswith('\n'):
                content += '\n'
            content += '\n'.join(new_lines) + '\n'
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)

def update_xml_configs(action_map):
    """
    更新 actions.xml 和 behaviors.xml 配置文件，调整锚点并插入各动作的自定义逻辑
    """
    global_conf_dir = os.path.join(BASE_DIR, "苗苗桌宠Shimeji", "conf")
    
    actions_src = os.path.join(global_conf_dir, "actions.xml")
    behaviors_src = os.path.join(global_conf_dir, "behaviors.xml")
    
    actions_path = os.path.join(CONF_DIR, "actions.xml")
    behaviors_path = os.path.join(CONF_DIR, "behaviors.xml")
    
    if not os.path.exists(actions_src) or not os.path.exists(behaviors_src):
        print("警告：未找到全局 actions.xml 或 behaviors.xml，跳过 XML 更新。")
        return
        
    # 每次都从全局干净的原文件复制一份，确保幂等性（防止重复追加）
    shutil.copy2(actions_src, actions_path)
    shutil.copy2(behaviors_src, behaviors_path)
        
    # ==========================================
    # 1. 更新 actions.xml
    # ==========================================
    print("正在更新 actions.xml 锚点和动画节点...")
    with open(actions_path, 'r', encoding='utf-8') as f:
        actions_content = f.read()
        
    GROUND_ANCHOR = "128,276"
    
    # 比例缩放锚点正则替换函数 - 整体上提 30 像素防止任务栏挡脚
    def scale_anchor(match):
        x = int(match.group(1))
        y = int(match.group(2))
        new_x = x * 2  # 横向放大两倍
        
        # 纵向映射
        if y == 128:
            new_y = 276  # 地面 (从 246 提到 276 以防被任务栏挡住)
        elif y == 48:
            new_y = 18   # 天花板 (天花板贴顶不变)
        elif y == 112:
            new_y = 260  # 悬空/半空 (从 230 提到 260 保持高度比例)
        elif y == 104:
            new_y = 246  # 绊倒 (从 216 提到 246)
        else:
            new_y = int(y * (276 / 128))
        return f'ImageAnchor="{new_x},{new_y}"'
        
    actions_content = re.sub(r'ImageAnchor="(\d+),(\d+)"', scale_anchor, actions_content)
    
    # 针对 GrabWall 和 ClimbWall 动作，将其 ImageAnchor="128,276" 修正为爪子贴墙的锚点 "85,128"，防止被截断
    grab_wall_pattern = r'(<Action Name="GrabWall"[^>]*>.*?</Action>)'
    def replace_grab_wall(m):
        return m.group(1).replace(f'ImageAnchor="{GROUND_ANCHOR}"', 'ImageAnchor="85,128"')
    actions_content = re.sub(grab_wall_pattern, replace_grab_wall, actions_content, flags=re.DOTALL)
    
    climb_wall_pattern = r'(<Action Name="ClimbWall"[^>]*>.*?</Action>)'
    def replace_climb_wall(m):
        return m.group(1).replace(f'ImageAnchor="{GROUND_ANCHOR}"', 'ImageAnchor="85,128"')
    actions_content = re.sub(climb_wall_pattern, replace_climb_wall, actions_content, flags=re.DOTALL)
    
    # 彻底解决被拖拽时的闪烁抖动与坐姿乱跳问题：将 Stand (shime1.png) 替换为拎脖子/拎袋子动作 (shime8.png)，LookUp 替换为偏斜拎姿势 (shime7/9.png)
    pinched_pattern = r'(<Action Name="Pinched"[^>]*>.*?</Action>)'
    def replace_pinched(m):
        txt = m.group(1)
        txt = txt.replace('Image="/shime1.png"', 'Image="/shime8.png"')
        txt = txt.replace('Image="/shime5.png"', 'Image="/shime7.png"')
        txt = txt.replace('Image="/shime6.png"', 'Image="/shime9.png"')
        return txt
    actions_content = re.sub(pinched_pattern, replace_pinched, actions_content, flags=re.DOTALL)
    
    resisting_pattern = r'(<Action Name="Resisting"[^>]*>.*?</Action>)'
    def replace_resisting(m):
        txt = m.group(1)
        txt = txt.replace('Image="/shime1.png"', 'Image="/shime8.png"')
        txt = txt.replace('Image="/shime5.png"', 'Image="/shime7.png"')
        txt = txt.replace('Image="/shime6.png"', 'Image="/shime9.png"')
        return txt
    actions_content = re.sub(resisting_pattern, replace_resisting, actions_content, flags=re.DOTALL)
    
    # 将默认静止待机的 Stand (呼吸眨眼 01) 动作升级为完整的 30 帧循环动画，让猫猫闲置时能够呼吸和眨眼！
    new_stand_poses = "".join([f'                <Pose Image="/shime_01_{i}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="0,0" Duration="4"/>\n' for i in range(30)])
    new_stand_action = f"""<Action Name="Stand" Type="Stay" BorderType="Floor">
            <Animation>
{new_stand_poses}            </Animation>
        </Action>"""
    stand_regex = r'<Action Name="Stand" Type="Stay" BorderType="Floor">.*?</Action>'
    actions_content = re.sub(stand_regex, new_stand_action, actions_content, flags=re.DOTALL)
    
    # 增加对 Bouncing 动作的重构：播放完整的 30 帧打滚动画（重复两遍共 60 帧，Duration=2 保持极度流畅且持续 4.8 秒）
    new_bouncing_poses = "".join([f'                <Pose Image="/shime_23_{i % 30}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="0,0" Duration="2"/>\n' for i in range(60)])
    new_bouncing_action = f"""<Action Name="Bouncing" Type="Animate" BorderType="Floor">
            <Animation>
{new_bouncing_poses}            </Animation>
        </Action>"""
    bouncing_regex = r'<Action Name="Bouncing" Type="Animate" BorderType="Floor">.*?</Action>'
    actions_content = re.sub(bouncing_regex, new_bouncing_action, actions_content, flags=re.DOTALL)
    
    # 缩短 HoldOntoWall 和 HoldOntoCeiling 的停留时间，从 20~60 秒缩短至 4~12 秒，防止桌宠在墙壁和天花板上长久挂起/卡死
    actions_content = actions_content.replace(
        '<ActionReference Name="GrabWall" Duration="${500+Math.random()*1000}"/>',
        '<ActionReference Name="GrabWall" Duration="${100+Math.random()*200}"/>'
    )
    actions_content = actions_content.replace(
        '<ActionReference Name="GrabCeiling" Duration="${500+Math.random()*1000}"/>',
        '<ActionReference Name="GrabCeiling" Duration="${100+Math.random()*200}"/>'
    )
    
    # 将默认坐下的 Sit (歪头沉思 22) 动作升级为完整的 30 帧循环动画，让猫猫坐下时歪头更加自然！
    new_sit_poses = "".join([f'                <Pose Image="/shime_22_{i}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="0,0" Duration="4"/>\n' for i in range(30)])
    new_sit_action = f"""<Action Name="Sit" Type="Stay" BorderType="Floor">
            <Animation>
{new_sit_poses}            </Animation>
        </Action>"""
    sit_regex = r'<Action Name="Sit" Type="Stay" BorderType="Floor">.*?</Action>'
    actions_content = re.sub(sit_regex, new_sit_action, actions_content, flags=re.DOTALL)
    
    # 寻找最高版本的 Walk 与 Run 动作，并配置合理的帧时长与移动速度，防止双腿抖动与溜冰
    walk_action = "15"
    for v in ["03", "02"]:
        if f"15_{v}" in action_map:
            walk_action = f"15_{v}"
            break
            
    run_action = walk_action
    for v in ["04", "03", "02", ""]:
        key = f"17_{v}" if v else "17"
        if key in action_map:
            run_action = key
            break
            
    # 新版 03 大幅降速，帧时长设为 2（15 FPS），移动速度放缓以契合步伐；新版 04 采用 Duration=1（30 FPS 原速）和 -3 移动位移
    walk_dur = 2 if "03" in walk_action else 1
    walk_vel = -1 if "03" in walk_action else -2
    
    if "04" in run_action:
        run_dur = 1
        run_vel = -3
        dash_vel = -5
    elif "03" in run_action:
        run_dur = 2
        run_vel = -3
        dash_vel = -5
    else:
        run_dur = 1
        run_vel = -4
        dash_vel = -8
        
    new_walk_poses = "".join([f'                <Pose Image="/shime_{walk_action}_{i}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="{walk_vel},0" Duration="{walk_dur}"/>\n' for i in range(30)])
    new_walk_action = f"""<Action Name="Walk" Type="Move" BorderType="Floor">
            <Animation>
{new_walk_poses}            </Animation>
        </Action>"""
    walk_regex = r'<Action Name="Walk" Type="Move" BorderType="Floor">.*?</Action>'
    actions_content = re.sub(walk_regex, new_walk_action, actions_content, flags=re.DOTALL)

    new_run_poses = "".join([f'                <Pose Image="/shime_{run_action}_{i}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="{run_vel},0" Duration="{run_dur}"/>\n' for i in range(30)])
    new_run_action = f"""<Action Name="Run" Type="Move" BorderType="Floor">
            <Animation>
{new_run_poses}            </Animation>
        </Action>"""
    run_regex = r'<Action Name="Run" Type="Move" BorderType="Floor">.*?</Action>'
    actions_content = re.sub(run_regex, new_run_action, actions_content, flags=re.DOTALL)

    new_dash_poses = "".join([f'                <Pose Image="/shime_{run_action}_{i}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="{dash_vel},0" Duration="{run_dur}"/>\n' for i in range(30)])
    new_dash_action = f"""<Action Name="Dash" Type="Move" BorderType="Floor">
            <Animation>
{new_dash_poses}            </Animation>
        </Action>"""
    dash_regex = r'<Action Name="Dash" Type="Move" BorderType="Floor">.*?</Action>'
    actions_content = re.sub(dash_regex, new_dash_action, actions_content, flags=re.DOTALL)
    
    # 构造自定义 Action 动画节点
    custom_actions_str = ""
    for action_id in sorted(action_map.keys()):
        custom_actions_str += f'\n\t\t<!-- 自定义动作 MiaoMiao_Action_{action_id} -->\n'
        custom_actions_str += f'\t\t<Action Name="MiaoMiao_Action_{action_id}" Type="Animate" BorderType="Floor">\n'
        custom_actions_str += f'\t\t\t<Animation>\n'
        
        # 检查是否存有音效文件
        sound_file = f"sound_{action_id}.wav"
        sound_path = os.path.join(OUTPUT_SHIMEJI_DIR, "sounds", sound_file)
        has_sound = os.path.exists(sound_path)
        
        for frame_idx in range(30):
            sound_attr = f' Sound="{sound_file}" Volume="-10.0"' if (frame_idx == 0 and has_sound) else ""
            custom_actions_str += f'\t\t\t\t<Pose Image="/shime_{action_id}_{frame_idx}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="0,0" Duration="4"{sound_attr} />\n'
        custom_actions_str += f'\t\t\t</Animation>\n'
        custom_actions_str += f'\t\t</Action>\n'
        
    # 插入到第一个 <ActionList> 尾部 (即第一个 </ActionList> 之前)
    first_end_idx = actions_content.find("</ActionList>")
    if first_end_idx != -1:
        actions_content = actions_content[:first_end_idx] + custom_actions_str + actions_content[first_end_idx:]
        
    # 构造自定义 Action 序列节点 (Behavior Reference) - 动画循环播放 2 遍并在结尾安排 3~5 秒随机呼吸待机以防动作快速切换
    custom_sequences_str = ""
    for action_id in sorted(action_map.keys()):
        custom_sequences_str += f'\n\t\t<!-- 自定义行为序列 MiaoMiao_Behavior_{action_id} -->\n'
        custom_sequences_str += f'\t\t<Action Name="MiaoMiao_Behavior_{action_id}" Type="Sequence" Loop="false">\n'
        custom_sequences_str += f'\t\t\t<ActionReference Name="MiaoMiao_Action_{action_id}" />\n'
        custom_sequences_str += f'\t\t\t<ActionReference Name="MiaoMiao_Action_{action_id}" />\n'
        custom_sequences_str += f'\t\t\t<ActionReference Name="Stand" Duration="${{90 + Math.random()*60}}" />\n'
        custom_sequences_str += f'\t\t</Action>\n'
        
    # 插入到第二个 <ActionList> 尾部 (即最后一个 </ActionList> 之前)
    last_end_idx = actions_content.rfind("</ActionList>")
    if last_end_idx != -1:
        actions_content = actions_content[:last_end_idx] + custom_sequences_str + actions_content[last_end_idx:]
        
    with open(actions_path, 'w', encoding='utf-8') as f:
        f.write(actions_content)
    print("actions.xml 更新完成！")
    
    # ==========================================
    # 2. 更新 behaviors.xml
    # ==========================================
    print("正在更新 behaviors.xml 随机触发节点与多级权重权重...")
    with open(behaviors_path, 'r', encoding='utf-8') as f:
        behaviors_content = f.read()
        
    # 将分裂/召唤新桌宠的频率设为 0，防止无限分裂产生大量猫咪
    behaviors_content = re.sub(
        r'(<Behavior\s+Name="SplitIntoTwo"\s+)Frequency="\d+"',
        r'\g<1>Frequency="0"',
        behaviors_content
    )
    behaviors_content = re.sub(
        r'(<Behavior\s+Name="PullUpShimeji"\s+)Frequency="\d+"',
        r'\g<1>Frequency="0"',
        behaviors_content
    )
    
    # 针对 2 级中权重内置状态（任务栏漫步、攀爬等，调整其调用权重为 80，使其适度触发且不喧宾夺主）
    tier2_behaviors = [
        "WalkAlongWorkAreaFloor", "WalkLeftAlongFloorAndSit", "WalkRightAlongFloorAndSit",
        "WalkLeftAndSit", "WalkRightAndSit", "ClimbAlongWall", "ClimbIEWall",
        "ClimbAlongCeiling", "WalkAlongIECeiling", "RunAlongIECeiling"
    ]
    for b_name in tier2_behaviors:
        behaviors_content = re.sub(
            r'(<Behavior\s+Name="' + b_name + r'"\s+)Frequency="\d+"',
            r'\g<1>Frequency="80"',
            behaviors_content
        )
        
    # 过滤掉 01(Stand), 14(Bag), 15(Walk), 16(Creep), 17(Run) 不作为独立地面随机动作，其余的且实际存在的动作均注册
    floor_actions_all = [
        "02", "02_02", "03", "04", "04_02", "05", "06", "06_02", "07", "07_02",
        "08", "08_02", "09", "09_02", "10", "10_02", "11", "11_02", "12", "13",
        "13_02", "13_03", "18", "19", "20", "20_02", "21", "22", "23", "24",
        "25", "25_03", "26", "26_02", "27"
    ]
    floor_actions = [a for a in floor_actions_all if a in action_map]
    
    # 针对 1 级高权重动作配置 Frequency=120，3 级低权重动作配置 Frequency=60
    high_weight_actions = [
        "22", "13", "13_02", "13_03", "18", "02", "02_02", "05", "06_02", "11_02", "25_03", "26_02"
    ]
    
    custom_behaviors_str = ""
    for act_id in floor_actions:
        freq = 120 if act_id in high_weight_actions else 60
        custom_behaviors_str += f'\n\t\t\t<Behavior Name="MiaoMiao_Behavior_{act_id}" Frequency="{freq}" />'
        
    # 寻找到 SplitIntoTwo 节点并插入在其下方
    target_pattern = r'(<Behavior\s+Name="SplitIntoTwo"\s+Frequency="0"\s+Condition="#\{mascot\.totalCount\s+&lt;\s+50\}"\s*/>)'
    match = re.search(target_pattern, behaviors_content)
    if match:
        behaviors_content = re.sub(target_pattern, r'\1' + custom_behaviors_str, behaviors_content)
    else:
        first_cond_end = behaviors_content.find("</Condition>")
        if first_cond_end != -1:
            behaviors_content = behaviors_content[:first_cond_end] + custom_behaviors_str + "\n\t\t" + behaviors_content[first_cond_end:]
            
    with open(behaviors_path, 'w', encoding='utf-8') as f:
        f.write(behaviors_content)
    print("behaviors.xml 更新完成！")

def main():
    print("==================================================")
    print("== 正在启动：苗苗桌宠视频转换与透明化提取工具 ==")
    print("==================================================")
    
    all_files = os.listdir(VIDEO_DIR)
    mp4_files = [f for f in all_files if f.lower().endswith('.mp4')]
    
    action_map = {}
    for filename in mp4_files:
        match = re.match(r"^(\d+)_([^\n\-\.]+)", filename)
        if match:
            idx = match.group(1)
            name = match.group(2).strip()
            
            suffix = ""
            suffix_match = re.search(r"-(\d+)", filename)
            if suffix_match:
                suffix = suffix_match.group(1)
                
            action_id = f"{idx}_{suffix}" if suffix else idx
            action_map[action_id] = {
                "filename": filename,
                "name": name,
                "idx_base": idx,
                "suffix": suffix
            }
                
    print(f"成功扫描到 {len(action_map)} 个唯一的猫咪动作视频。")
    
    frames_dict = {}
    for action_id, info in sorted(action_map.items()):
        filename = info["filename"]
        name = info["name"]
        idx_base = info["idx_base"]
        video_path = os.path.join(VIDEO_DIR, filename)
        
        output_folder = os.path.join(OUTPUT_ASSETS_DIR, f"{action_id}_{name}")
        print(f"正在转换 [{action_id}_{name}] (源文件: {filename})...")
        
        # 提取视频音效并同步保存到 sounds 和 sound 文件夹中
        wav_name = f"sound_{action_id}.wav"
        sounds_path = os.path.join(OUTPUT_SHIMEJI_DIR, "sounds", wav_name)
        sound_path = os.path.join(OUTPUT_SHIMEJI_DIR, "sound", wav_name)
        
        has_audio = extract_audio_from_mp4(video_path, sounds_path)
        if has_audio:
            os.makedirs(os.path.join(OUTPUT_SHIMEJI_DIR, "sound"), exist_ok=True)
            shutil.copy2(sounds_path, sound_path)
            print(f"  [音效] 成功从视频中提取音效并同步至 sound/sounds 文件夹。")
        else:
            print(f"  [音效] 视频未包含有效音频轨道，跳过音效提取。")
            
        # 针对新旧不同版本的动作进行居中与帧范围配置
        is_moving = (idx_base in ["15", "16", "17"])
        is_climb = (idx_base == "28")
        if idx_base == "15" and info["suffix"] == "03":
            # 任务栏漫步-03 精准单步跨步循环区间：52-83 帧
            frames = process_video_to_frames(video_path, output_folder, target_frames_count=30, start_frame=52, end_frame=83, static_center=False, is_climb=is_climb)
        elif idx_base == "17" and info["suffix"] == "04":
            # 全程小跑-04 精准跑动循环区间：64-89 帧
            frames = process_video_to_frames(video_path, output_folder, target_frames_count=30, start_frame=64, end_frame=89, static_center=False, is_climb=is_climb)
        elif idx_base == "17" and info["suffix"] == "03":
            # 任务栏小跑-03 精准小跑跨步循环区间：65-89 帧
            frames = process_video_to_frames(video_path, output_folder, target_frames_count=30, start_frame=65, end_frame=89, static_center=False, is_climb=is_climb)
        elif idx_base == "15" and info["suffix"] != "03":
            # 只有老版本 15 才限制帧范围 100~150 并使用动态居中
            frames = process_video_to_frames(video_path, output_folder, target_frames_count=30, start_frame=100, end_frame=150, static_center=False, is_climb=is_climb)
        elif idx_base in ["15", "16", "17"]:
            frames = process_video_to_frames(video_path, output_folder, target_frames_count=30, static_center=False, is_climb=is_climb)
        else:
            frames = process_video_to_frames(video_path, output_folder, target_frames_count=30, static_center=True, is_climb=is_climb)
            
        frames_dict[action_id] = frames
        
        for f_idx, frame in enumerate(frames):
            shime_custom_path = os.path.join(OUTPUT_SHIMEJI_DIR, f"shime_{action_id}_{f_idx}.png")
            save_image(shime_custom_path, frame)
            
    print(f"所有透明 PNG 帧已成功保存至资产目录: {OUTPUT_ASSETS_DIR}")
    print(f"所有自定义分帧已保存至: {OUTPUT_SHIMEJI_DIR}")
    
    # ==================================================
    # 映射输出至 Shimeji-ee 标准 46 帧
    # ==================================================
    print("\n正在生成 Shimeji-ee 标准 46 帧图片包...")
    
    # 动态解析行走、奔跑和潜行对应的最新动作ID
    walk_action = "15"
    for v in ["03", "02"]:
        if f"15_{v}" in action_map:
            walk_action = f"15_{v}"
            break
            
    run_action = walk_action
    for v in ["03", "02", ""]:
        key = f"17_{v}" if v else "17"
        if key in action_map:
            run_action = key
            break
        
    creep_action = "16"
    if "16_02" in action_map:
        creep_action = "16_02"
        
    # 寻找爬墙/爬窗帘的创意动作（有则使用，无则使用 creep 旋转 90 度兜底）
    wall_action = creep_action
    wall_rot = 90
    for aid, info in action_map.items():
        if "爬墙" in info["filename"] or "爬窗帘" in info["filename"]:
            wall_action = aid
            wall_rot = 0
            break
            
    # 寻找天花板/被拎着脖子移动的创意动作（有则使用，无则使用漫步旋转 180 度兜底）
    ceil_action = walk_action
    ceil_rot = 180
    for aid, info in action_map.items():
        if "拎" in info["filename"] and ("顶部" in info["filename"] or "天花板" in info["filename"] or "窗口" in info["filename"]):
            ceil_action = aid
            ceil_rot = 0
            break
    else:
        for aid, info in action_map.items():
            if "被拎" in info["filename"] or "拎着脖子" in info["filename"]:
                ceil_action = aid
                ceil_rot = 0
                break
                
    # 鼠标拖拽按下时，强制使用基础的塑料袋动作 (14)，不使用拎脖子 (14_03)
    pinched_action = "14"
        
    standard_mapping = {
        7: (pinched_action, 0, 0),      # Pinched Left
        8: (pinched_action, 9, 0),      # Pinched Center
        9: (pinched_action, 17, 0),     # Pinched Right
        10: (pinched_action, 25, 0),    # Pinched Far Right
        11: ("22", 0, 0),               # Sit
        12: (wall_action, 0, wall_rot),    # Climb Wall 1
        13: (wall_action, 10, wall_rot),   # Climb Wall 2
        14: (wall_action, 20, wall_rot),   # Climb Wall 3
        15: ("05", 0, 0),      # Look Up Left
        16: ("05", 12, 0),     # Tilted Head
        17: ("05", 25, 0),     # Look Up Right
        18: ("23", 0, 0),      # Bouncing 1 (打滚起手)
        19: ("23", 15, 0),     # Bouncing 2
        20: (creep_action, 0, 0),      # Creep 1 (潜行)
        21: (creep_action, 15, 0),     # Creep 2
        22: (run_action, 0, 0),        # Jump (用奔跑的首帧替代已被删除的疯跑)
        23: (ceil_action, 0, ceil_rot),    # Climb Ceiling 1 (天花板移动或被拎着脖子)
        24: (ceil_action, 10, ceil_rot),   # Climb Ceiling 2
        25: (ceil_action, 20, ceil_rot),   # Climb Ceiling 3
        26: ("08_02" if "08_02" in action_map else "08", 0, 0),      # Sit looking left (揣手手)
        27: ("22", 0, 0),      # Look High Left
        28: ("22", 15, 0),     # Look High Right
        29: ("22", 29, 0),     # Look Right
        30: ("10_02" if "10_02" in action_map else "10", 0, 0),      # Sit legs up (弹贝斯)
        31: ("01", 0, 0),      # Sit dangling legs 1
        32: ("01", 0, 0),      # Sit dangling legs 2
        33: ("01", 0, 0),      # Sit dangling legs 3
        34: ("09_02" if "09_02" in action_map else "09", 0, 0),      # Edge 1 (蹭屏幕)
        35: ("09_02" if "09_02" in action_map else "09", 10, 0),     # Edge 2
        36: ("09_02" if "09_02" in action_map else "09", 20, 0),     # Edge 3
        37: (run_action, 5, 0),        # Throw (用奔跑帧替代)
        38: ("23", 0, 0),      # Split 1 (打滚分身)
        39: ("23", 6, 0),      # Split 2
        40: ("23", 12, 0),     # Split 3
        41: ("23", 18, 0),     # Split 4
        42: ("23", 0, 0),      # Split 5
        43: ("23", 6, 0),      # Split 6
        44: ("23", 12, 0),     # Split 7
        45: ("23", 18, 0),     # Split 8
        46: ("23", 24, 0),     # Split 9
    }
    
    # 逐一生成这 46 张标准图片
    for std_idx, mapping in standard_mapping.items():
        src_act, src_frame_idx, rot_angle = mapping
        if src_act in frames_dict and len(frames_dict[src_act]) > src_frame_idx:
            src_img = frames_dict[src_act][src_frame_idx]
            final_img = rotate_image(src_img, rot_angle)
            std_path = os.path.join(OUTPUT_SHIMEJI_DIR, f"shime{std_idx}.png")
            save_image(std_path, final_img)
            
    # 备用容错：填充没有成功生成的标准帧
    default_img = load_image(os.path.join(OUTPUT_SHIMEJI_DIR, "shime1.png"), cv2.IMREAD_UNCHANGED)
    if default_img is not None:
        for i in range(1, 47):
            path = os.path.join(OUTPUT_SHIMEJI_DIR, f"shime{i}.png")
            if not os.path.exists(path):
                save_image(path, default_img)
                
    print(f"标准 46 帧图片包生成完毕。")
    
    # ==================================================
    # 更新 XML 配置文件与属性翻译文件
    # ==================================================
    update_xml_configs(action_map)
    update_properties_translations(action_map)
    
    print("\n==================================================")
    print("== 恭喜！苗苗桌宠 Shimeji 资源打包及 XML 配置全部完成！ ==")
    print("==================================================")

if __name__ == "__main__":
    main()
