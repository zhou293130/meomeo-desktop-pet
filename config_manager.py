import os
import re
import json
import shutil
import subprocess
import zipfile
import ctypes
import time

class MascotConfigManager:
    def __init__(self, project_dir):
        self.project_dir = project_dir
        # 对用户统一称为 MEO桌宠运行器。兼容旧文件夹仅用于升级过程，
        # 不会删除或重建旧动作文件。
        runner_dir = os.path.join(project_dir, "MEO桌宠运行器")
        legacy_runner_dir = os.path.join(project_dir, "苗苗桌宠Shimeji")
        if not os.path.isdir(runner_dir) and os.path.isdir(legacy_runner_dir):
            try:
                # 仅改目录展示名，不改内部素材、动作 XML 或 JRE；失败时保留旧目录继续可用。
                os.rename(legacy_runner_dir, runner_dir)
                print("[升级完成] 已将旧桌宠运行目录改名为：MEO桌宠运行器")
            except OSError as exc:
                print(f"[升级提示] 旧桌宠运行目录暂时无法改名，关闭旧桌宠后重试：{exc}")
        self.shimeji_dir = runner_dir if os.path.isdir(runner_dir) else legacy_runner_dir
        self.conf_dir = os.path.join(self.shimeji_dir, "conf")
        
        # XML 路径 (特指 MiaoMiao 角色的 conf 目录以生效)
        pet_conf_dir = os.path.join(self.shimeji_dir, "img", "MiaoMiao", "conf")
        self.actions_xml_path = os.path.join(pet_conf_dir, "actions.xml")
        self.behaviors_xml_path = os.path.join(pet_conf_dir, "behaviors.xml")
        
        # JSON 路径
        self.mapping_json_path = os.path.join(project_dir, "mapping_config.json")
        
        # properties 路径
        self.settings_properties_path = os.path.join(self.conf_dir, "settings.properties")
        self.imageset_properties_path = os.path.join(self.shimeji_dir, "img", "MiaoMiao", "imageset.properties")
        
        # 备份目录
        self.backup_dir = os.path.join(project_dir, "backups")
        os.makedirs(self.backup_dir, exist_ok=True)
        self._backup_done = False
        self.pid_file_path = os.path.join(project_dir, ".desktop_pet.pid")
        
        # 默认基础锚点
        self.base_anchor_x = 128
        self.base_anchor_y = 276

    def backup_configs(self):
        """
        每次程序运行只备份一次，避免连续安装动作时堆积大量重复文件。
        """
        if self._backup_done:
            return
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        for fpath in [self.actions_xml_path, self.behaviors_xml_path, self.mapping_json_path, self.settings_properties_path, self.imageset_properties_path]:
            if os.path.exists(fpath):
                fname = os.path.basename(fpath)
                backup_name = f"{timestamp}_{fname}"
                shutil.copy2(fpath, os.path.join(self.backup_dir, backup_name))
        self._backup_done = True
        print(f"[备份成功] 已将配置文件备份至: {self.backup_dir}")

    def load_mapping_json(self):
        """
        读取 mapping_config.json
        """
        if not os.path.exists(self.mapping_json_path):
            return {}
        with open(self.mapping_json_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def save_mapping_json(self, data):
        """
        保存 mapping_config.json
        """
        with open(self.mapping_json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def apply_settings(self, scale_percent, walk_speed, walk_dur, run_speed, run_dur):
        """
        修改本地 XML 中的尺寸缩放、慢走速度/帧率、奔跑速度/帧率
        同时修改全局与图片集的缩放属性 (Scale & scale)
        """
        self.backup_configs()
        
        # ==========================================
        # 1. 计算整数倍缩放值 (限制在 1 - 4 倍之间)
        # ==========================================
        scale_val = max(1, min(4, round(scale_percent / 100.0)))
        
        # 写入全局 settings.properties (大写 + 小写 + Scaling=X.0)
        if os.path.exists(self.settings_properties_path):
            with open(self.settings_properties_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            new_lines = [l for l in lines if not l.strip().startswith("Scale=") and not l.strip().startswith("scale=") and not l.strip().startswith("Scaling=")]
            new_lines.append(f"Scaling={scale_val}.0\n")
            new_lines.append(f"Scale={scale_val}\n")
            new_lines.append(f"scale={scale_val}\n")
            with open(self.settings_properties_path, 'w', encoding='utf-8') as f:
                f.writelines(new_lines)
            print(f"[全局属性更新] 已写入 settings.properties: Scaling={scale_val}.0")

        # 写入图片集 imageset.properties (大写 + 小写 + Scaling=X.0，确保 100% 覆盖)
        imageset_lines = []
        if os.path.exists(self.imageset_properties_path):
            with open(self.imageset_properties_path, 'r', encoding='utf-8') as f:
                imageset_lines = f.readlines()
        new_img_lines = [l for l in imageset_lines if not l.strip().startswith("Scale=") and not l.strip().startswith("scale=") and not l.strip().startswith("Scaling=")]
        new_img_lines.append(f"Scaling={scale_val}.0\n")
        new_img_lines.append(f"Scale={scale_val}\n")
        new_img_lines.append(f"scale={scale_val}\n")
        # 写入或创建该文件
        with open(self.imageset_properties_path, 'w', encoding='utf-8') as f:
            f.writelines(new_img_lines)
        print(f"[角色属性更新] 已写入 imageset.properties: Scaling={scale_val}.0")

        # ==========================================
        # 2. 读入并更新 actions.xml 的动作速度与帧率 (不修改 ImageAnchor 对齐锚点，由 Java 程序根据 Scaling 属性自动进行缩放渲染)
        # ==========================================
        with open(self.actions_xml_path, 'r', encoding='utf-8') as f:
            content = f.read()

        scale_factor = scale_percent / 100.0

        # ==========================================
        # 3. 修改 Walk 动作的帧率(Duration)与移动位移(Velocity)
        # ==========================================
        walk_pattern = r'(<Action Name="Walk"[^>]*>.*?</Action>)'
        walk_match = re.search(walk_pattern, content, flags=re.DOTALL)
        if walk_match:
            walk_block = walk_match.group(1)
            walk_block = re.sub(r'Velocity="-\d+,0"', f'Velocity="-{walk_speed},0"', walk_block)
            walk_block = re.sub(r'Duration="\d+"', f'Duration="{walk_dur}"', walk_block)
            content = content.replace(walk_match.group(1), walk_block)

        # ==========================================
        # 4. 修改 Run 动作的帧率(Duration)与移动位移(Velocity)
        # ==========================================
        run_pattern = r'(<Action Name="Run"[^>]*>.*?</Action>)'
        run_match = re.search(run_pattern, content, flags=re.DOTALL)
        if run_match:
            run_block = run_match.group(1)
            run_block = re.sub(r'Velocity="-\d+,0"', f'Velocity="-{run_speed},0"', run_block)
            run_block = re.sub(r'Duration="\d+"', f'Duration="{run_dur}"', run_block)
            content = content.replace(run_match.group(1), run_block)

        # 5. 写回 actions.xml
        with open(self.actions_xml_path, 'w', encoding='utf-8') as f:
            f.write(content)
            
        # 同步更新 json 中的大小与速度缓存
        json_data = self.load_mapping_json()
        json_data["pet_scale"] = scale_factor
        if "base_actions" in json_data:
            json_data["base_actions"]["Walk"]["velocity"] = [-int(walk_speed), 0]
            json_data["base_actions"]["Walk"]["duration"] = int(walk_dur)
            json_data["base_actions"]["Run"]["velocity"] = [-int(run_speed), 0]
            json_data["base_actions"]["Run"]["duration"] = int(run_dur)
        self.save_mapping_json(json_data)
        
        print("[设置应用完成] actions.xml 已更新尺寸与速度。")

    def update_behavior_weights(self, action_weights):
        """
        修改 behaviors.xml 中各个动作的触发概率 (Frequency)
        """
        self.backup_configs()
        
        with open(self.behaviors_xml_path, 'r', encoding='utf-8') as f:
            content = f.read()

        for b_name, freq in action_weights.items():
            pattern = r'(<Behavior\s+Name="' + re.escape(b_name) + r'"\s+Frequency=")\d+(")'
            if re.search(pattern, content):
                content = re.sub(pattern, rf'\g<1>{freq}\g<2>', content)
            else:
                if freq > 0:
                    insert_str = f'\n\t\t\t<Behavior Name="{b_name}" Frequency="{freq}" />'
                    target = r'(<Behavior\s+Name="SplitIntoTwo"[^>]*?>)'
                    content = re.sub(target, rf'\1{insert_str}', content)

        with open(self.behaviors_xml_path, 'w', encoding='utf-8') as f:
            f.write(content)
        print("[权重更新完成] behaviors.xml 已更新动作触发概率。")

    def get_existing_behavior_names(self):
        """
        读取 properties 中已存在的所有显示名称 (值)
        """
        existing_names = set()
        prop_files = ["behaviornames_zh_CN.properties", "user-behaviornames.properties"]
        for fname in prop_files:
            fpath = os.path.join(self.conf_dir, fname)
            if os.path.exists(fpath):
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        for line in f:
                            line = line.strip()
                            if not line or line.startswith('#'):
                                continue
                            if '=' in line:
                                parts = line.split('=', 1)
                                val = parts[1].strip()
                                if val:
                                    existing_names.add(val)
                except Exception as e:
                    print(f"[警告] 读取翻译文件 {fname} 出错: {e}")
        return existing_names

    def import_action_zip(self, zip_path):
        """
        校验并导入新动作 Zip 包。
        """
        if not zipfile.is_zipfile(zip_path):
            print(f"[错误] 不是合法的 zip 动作包: {zip_path}")
            return False

        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                total_size = 0
                temp_root = os.path.abspath(tmpdir)
                for member in zip_ref.infolist():
                    total_size += member.file_size
                    if total_size > 100 * 1024 * 1024:
                        print("[错误] 动作包解压后超过 100MB，已拒绝导入。")
                        return False
                    target_path = os.path.abspath(os.path.join(temp_root, member.filename))
                    if os.path.commonpath([temp_root, target_path]) != temp_root:
                        print(f"[错误] 动作包包含越界路径，已拒绝导入: {member.filename}")
                        return False
                zip_ref.extractall(tmpdir)

            config_file = os.path.join(tmpdir, "config.json")
            if not os.path.exists(config_file):
                print("[错误] 动作包内缺少 config.json 描述文件！")
                return False
                
            with open(config_file, 'r', encoding='utf-8') as f:
                action_info = json.load(f)
                
            action_id = action_info.get("action_id")
            action_name = action_info.get("action_name")
            if not action_id or not action_name:
                print("[错误] config.json 中缺少 action_id 或 action_name！")
                return False
            if not re.fullmatch(r"[a-z0-9_-]{1,64}", str(action_id)):
                print("[错误] config.json 中的 action_id 不合法！")
                return False
            action_name = re.sub(r'[\x00-\x1f\\/:*?"<>|]', '', str(action_name)).strip()[:64]
            if not action_name:
                print("[错误] config.json 中的 action_name 不合法！")
                return False

            expected_frames = {f"frame_{index}.png" for index in range(30)}
            actual_frames = {name for name in os.listdir(tmpdir) if name.startswith("frame_") and name.endswith(".png")}
            if not expected_frames.issubset(actual_frames):
                print(f"[错误] 动作包帧不完整，需要 30 帧，实际有效帧数: {len(expected_frames & actual_frames)}")
                return False

            target_img_dir = os.path.join(self.shimeji_dir, "img", "MiaoMiao")
            if not os.path.isdir(target_img_dir):
                print(f"[错误] 找不到桌宠图片目录: {target_img_dir}")
                return False

            # 所有输入校验完成后再备份和修改正式配置。
            self.backup_configs()

            # 剥离后缀的 8 位 UUID，还原原始名称 (例如 捂脸睡_a7047c38 -> 捂脸睡)
            base_name = re.sub(r'_[a-f0-9]{8}$', '', action_name)
            
            # 获取当前已存在的所有显示名称
            existing_names = self.get_existing_behavior_names()
            
            # 计算不重名的 unique_name
            unique_name = base_name
            if unique_name in existing_names:
                counter = 2
                while f"{base_name}-{counter:02d}" in existing_names or f"{base_name}-{counter}" in existing_names:
                    counter += 1
                unique_name = f"{base_name}-{counter:02d}"
            
            action_name = unique_name
            print(f"[命名规则应用] 原始名称: {action_info.get('action_name')} -> 去重后名称: {action_name}")
                
            for fname in os.listdir(tmpdir):
                if fname.startswith("frame_") and fname.endswith(".png"):
                    frame_idx = fname.split("_")[1].split(".")[0]
                    target_name = f"shime_{action_id}_{frame_idx}.png"
                    shutil.copy2(
                        os.path.join(tmpdir, fname),
                        os.path.join(target_img_dir, target_name)
                    )
                elif fname.endswith(".wav"):
                    sound_dest1 = os.path.join(target_img_dir, "sounds", f"sound_{action_id}.wav")
                    sound_dest2 = os.path.join(target_img_dir, "sound", f"sound_{action_id}.wav")
                    os.makedirs(os.path.dirname(sound_dest1), exist_ok=True)
                    os.makedirs(os.path.dirname(sound_dest2), exist_ok=True)
                    shutil.copy2(os.path.join(tmpdir, fname), sound_dest1)
                    shutil.copy2(os.path.join(tmpdir, fname), sound_dest2)
                    
            with open(self.actions_xml_path, 'r', encoding='utf-8') as f:
                actions_content = f.read()

            # 同一个动作包可能被用户重复点击安装。内部 action_id 不变时，
            # 应视为“更新动作”，先移除旧定义再写入最新版，避免 Shimeji
            # 因同名 Action 重复而拒绝加载整个配置。
            actions_content, replaced_count = self._remove_custom_action_definitions(
                actions_content,
                action_id,
            )
            if replaced_count:
                print(f"[更新动作] 已替换同一动作包的 {replaced_count} 个旧配置节点。")
                
            GROUND_ANCHOR = f"{int(self.base_anchor_x * 1.0)},{int(self.base_anchor_y * 1.0)}"
            custom_action_str = f'\n\t\t<!-- 自定义导入动作 MiaoMiao_Action_{action_id} -->\n'
            custom_action_str += f'\t\t<Action Name="MiaoMiao_Action_{action_id}" Type="Animate" BorderType="Floor">\n'
            custom_action_str += f'\t\t\t<Animation>\n'
            
            has_sound = os.path.exists(os.path.join(target_img_dir, "sounds", f"sound_{action_id}.wav"))
            sound_attr = f' Sound="sound_{action_id}.wav" Volume="-10.0"' if has_sound else ""
            
            for i in range(30):
                pose_sound = sound_attr if i == 0 else ""
                custom_action_str += f'\t\t\t\t<Pose Image="/shime_{action_id}_{i}.png" ImageAnchor="{GROUND_ANCHOR}" Velocity="0,0" Duration="4"{pose_sound} />\n'
            custom_action_str += f'\t\t\t</Animation>\n'
            custom_action_str += f'\t\t</Action>\n'
            
            first_end_idx = actions_content.find("</ActionList>")
            if first_end_idx != -1:
                actions_content = actions_content[:first_end_idx] + custom_action_str + actions_content[first_end_idx:]
                
            custom_seq_str = f'\n\t\t<!-- 自定义导入行为序列 MiaoMiao_Behavior_{action_id} -->\n'
            custom_seq_str += f'\t\t<Action Name="MiaoMiao_Behavior_{action_id}" Type="Sequence" Loop="false">\n'
            custom_seq_str += f'\t\t\t<ActionReference Name="MiaoMiao_Action_{action_id}" />\n'
            custom_seq_str += f'\t\t\t<ActionReference Name="MiaoMiao_Action_{action_id}" />\n'
            custom_seq_str += f'\t\t\t<ActionReference Name="Stand" Duration="${{90 + Math.random()*60}}" />\n'
            custom_seq_str += f'\t\t</Action>\n'
            
            last_end_idx = actions_content.rfind("</ActionList>")
            if last_end_idx != -1:
                actions_content = actions_content[:last_end_idx] + custom_seq_str + actions_content[last_end_idx:]
                
            with open(self.actions_xml_path, 'w', encoding='utf-8') as f:
                f.write(actions_content)
                
            json_data = self.load_mapping_json()
            if "custom_actions" not in json_data:
                json_data["custom_actions"] = []
                
            if not any(a["action_id"] == action_id for a in json_data["custom_actions"]):
                json_data["custom_actions"].append({
                    "action_id": action_id,
                    "action_name": action_name,
                    "trigger_weight": 60
                })
            self.save_mapping_json(json_data)
            
            self.update_behavior_weights({f"MiaoMiao_Behavior_{action_id}": 60})
            self.update_translations(action_id, action_name)
            
            print(f"[导入动作成功] 新动作 {action_name} ({action_id}) 已成功解压并完成 XML/JSON 配置。")
            return True

    def update_translations(self, action_id, action_name):
        """
        向 behaviornames_zh_CN.properties 和 user-behaviornames.properties 写入中文翻译
        """
        prop_files = ["behaviornames_zh_CN.properties", "user-behaviornames.properties"]
        key = f"MiaoMiao_Behavior_{action_id}"
        
        for fname in prop_files:
            fpath = os.path.join(self.conf_dir, fname)
            if not os.path.exists(fpath):
                continue
                
            with open(fpath, 'r', encoding='utf-8') as f:
                content = f.read()
                
            if key not in content:
                if not content.endswith('\n'):
                    content += '\n'
                content += f"{key}={action_name}\n"
                with open(fpath, 'w', encoding='utf-8') as f:
                    f.write(content)

    @staticmethod
    def _remove_custom_action_definitions(actions_content, action_id):
        """移除指定 action_id 的动作与行为序列定义，供重复安装时原位更新。"""
        removed_count = 0
        for prefix in ("MiaoMiao_Action_", "MiaoMiao_Behavior_"):
            definition_name = f"{prefix}{action_id}"
            pattern = re.compile(
                rf'\s*(?:<!--[^>]*{re.escape(definition_name)}[^>]*-->\s*)?'
                rf'<Action Name="{re.escape(definition_name)}"[^>]*>.*?</Action>\s*',
                re.DOTALL,
            )
            actions_content, current_count = pattern.subn("\n", actions_content)
            removed_count += current_count
        return actions_content, removed_count

    def _repair_duplicate_custom_action_definitions(self):
        """保留每个自定义动作的最后一份定义，修复旧版重复导入造成的配置冲突。"""
        if not os.path.isfile(self.actions_xml_path):
            return []

        with open(self.actions_xml_path, 'r', encoding='utf-8') as actions_file:
            actions_content = actions_file.read()

        block_pattern = re.compile(
            r'\s*(?:<!--[^>]*-->\s*)?'
            r'<Action Name="(?P<name>MiaoMiao_(?:Action|Behavior)_[^"]+)"[^>]*>'
            r'.*?</Action>\s*',
            re.DOTALL,
        )
        matches = list(block_pattern.finditer(actions_content))
        last_occurrence = {}
        for index, match in enumerate(matches):
            last_occurrence[match.group("name")] = index

        duplicate_names = sorted({
            match.group("name")
            for index, match in enumerate(matches)
            if last_occurrence[match.group("name")] != index
        })
        if not duplicate_names:
            return []

        pieces = []
        cursor = 0
        for index, match in enumerate(matches):
            pieces.append(actions_content[cursor:match.start()])
            if last_occurrence[match.group("name")] == index:
                pieces.append(match.group(0))
            cursor = match.end()
        pieces.append(actions_content[cursor:])

        with open(self.actions_xml_path, 'w', encoding='utf-8') as actions_file:
            actions_file.write("".join(pieces))
        print(f"[自动修复] 已清理 {len(duplicate_names)} 个重复的自定义动作名称。")
        return duplicate_names

    def _get_process_executable(self, pid):
        """使用 Windows API 查询指定 PID 的可执行文件，避免误关其它 Java 程序。"""
        if os.name != "nt":
            return ""
        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, int(pid))
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = ctypes.c_ulong(len(buffer))
            ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
            return buffer.value if ok else ""
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)

    def _stop_managed_mascot(self, javaw_path):
        """只停止由本程序记录的桌宠 PID。"""
        if not os.path.exists(self.pid_file_path):
            return
        try:
            with open(self.pid_file_path, 'r', encoding='utf-8') as pid_file:
                pid = int(pid_file.read().strip())
            executable = self._get_process_executable(pid)
            if executable and os.path.normcase(os.path.abspath(executable)) == os.path.normcase(os.path.abspath(javaw_path)):
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                    creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
                )
                print(f"  已停止本程序管理的旧桌宠进程 PID={pid}。")
            elif executable:
                print(f"  PID={pid} 已被其他程序使用，为安全起见不终止。")
        except (OSError, ValueError) as e:
            print(f"  读取或停止旧桌宠进程失败: {e}")
        finally:
            try:
                os.remove(self.pid_file_path)
            except OSError:
                pass

    def _missing_pose_images(self):
        """返回 actions.xml 中有引用、但角色图片目录里不存在的图片文件名。"""
        target_img_dir = os.path.join(self.shimeji_dir, "img", "MiaoMiao")
        if not os.path.isfile(self.actions_xml_path) or not os.path.isdir(target_img_dir):
            return ["桌宠动作配置或图片目录不存在"]

        with open(self.actions_xml_path, 'r', encoding='utf-8') as actions_file:
            actions_content = actions_file.read()
        # 只接受单层文件名，避免把 XML 中的异常路径带入文件系统操作。
        referenced_images = set(re.findall(r'Image="/([^"/]+)"', actions_content))
        return sorted(
            image_name
            for image_name in referenced_images
            if not os.path.isfile(os.path.join(target_img_dir, image_name))
        )

    def _repair_legacy_pose_images(self):
        """
        修复旧版曾把自定义动作图片放到 Shimeji 根目录的问题。
        只复制 actions.xml 正在引用且目标目录缺失的同名图片，不移动或删除旧文件。
        """
        target_img_dir = os.path.join(self.shimeji_dir, "img", "MiaoMiao")
        missing_images = self._missing_pose_images()
        repaired = []
        for image_name in missing_images:
            legacy_path = os.path.join(self.shimeji_dir, image_name)
            target_path = os.path.join(target_img_dir, image_name)
            if os.path.isfile(legacy_path) and os.path.isdir(target_img_dir):
                shutil.copy2(legacy_path, target_path)
                repaired.append(image_name)

        if repaired:
            print(f"[自动修复] 已将 {len(repaired)} 张旧动作图片恢复到正确目录。")
        return self._missing_pose_images()

    def restart_mascot(self):
        """安全重启由 MeoMeo桌宠 启动的桌宠进程。"""
        print("正在尝试重启桌宠进程...")
        javaw_path = os.path.join(self.shimeji_dir, "jre", "bin", "javaw.exe")
        jar_path = os.path.join(self.shimeji_dir, "ShimejiEE.jar")

        if os.path.exists(javaw_path) and os.path.exists(jar_path):
            try:
                missing_images = self._repair_legacy_pose_images()
                if missing_images:
                    preview = "、".join(missing_images[:3])
                    suffix = "……" if len(missing_images) > 3 else ""
                    print(
                        f"[错误] 桌宠动作图片缺失 {len(missing_images)} 张：{preview}{suffix}。"
                        "已停止启动，避免出现 Java 的 null 报错。"
                    )
                    return False
                self._repair_duplicate_custom_action_definitions()
                self._stop_managed_mascot(javaw_path)
                env = os.environ.copy()
                env["__COMPAT_LAYER"] = "GDIDPISCALING DPIUNAWARE"

                process = subprocess.Popen(
                    [
                        javaw_path,
                        "-Dsun.java2d.noddraw=true",
                        "-Dsun.java2d.d3d=false",
                        "-jar",
                        "ShimejiEE.jar"
                    ], 
                    cwd=self.shimeji_dir,
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
                )
                with open(self.pid_file_path, 'w', encoding='utf-8') as pid_file:
                    pid_file.write(str(process.pid))
                print("[启动成功] 新桌宠实例已直接成功拉起！")
                return True
            except Exception as e:
                print(f"[错误] 无法直接拉起桌宠进程: {e}")
                return False
        else:
            print(f"[错误] 未找到 javaw.exe 或 ShimejiEE.jar: {javaw_path}")
            return False

if __name__ == "__main__":
    mgr = MascotConfigManager(os.path.dirname(os.path.abspath(__file__)))
    print(mgr.load_mapping_json())
