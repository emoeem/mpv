-- screenshot-smart.lua - 截图等待首帧 + 有界重试
--
-- 背景（2026-11-18 实机诊断）：mpv 的 `screenshot` 在「起播首帧尚未渲染」或
-- 「在线流清晰度切换重建 VO」的窗口内会报
--   [vo/gpu-next] No frames available to take screenshot of, is a file loaded?
-- 4K AV1 网络流的首帧窗口可达 3 秒以上（demux/硬解协商/着色器编译/dynamic_crop
-- 统计），固定 3s 重试不够。本版改为：
--   1. 截止时间制（默认 20s），不再限定次数；
--   2. `vo-configured` 门控：首帧前不发必败命令（不再刷 vo 错误日志），
--      VO 就绪后立即尝试，失败才继续按间隔重试；
--   3. 换文件/停止播放自动放弃。
--
-- 接口：script-message-to screenshot_smart take [video|subtitles|window|""] [extra...]
--       空目标 = 按当前截图配置（与 uosc 相机按钮、`screenshot` 裸命令同义）。
-- 接管：input.conf 的 s/S/CTRL+s/CTRL+S、uosc 相机按钮、uosc 设置菜单 Screenshot 项。
--       逐帧连拍（ALT+s/ALT+S）保持原生行为。

local mp = require 'mp'
local opts = require 'mp.options'

local o = {
    window = 20,          -- 总等待窗口（秒），覆盖 4K 流慢启动
    interval = 0.5,       -- 重试间隔秒
    show_waiting = 'yes', -- 等帧期间 OSD 提示
}
opts.read_options(o, 'screenshot_smart')

local pending = 0   -- 并发守卫：连续按多次不叠加重试队列

local function take(target, extra, deadline, attempt)
    -- 无文件时直接失败（保留 mpv 原始报错语义）
    if not mp.get_property('path') then
        mp.osd_message('截图失败：当前没有加载的文件', 2)
        pending = pending - 1
        return
    end

    -- 门控 1: 首帧未被 VO 展示 → 不发命令，纯等待 (零日志噪声)。
    -- vo-configured 会先于首帧翻转 (4K 流实测), estimated-vf-fps > 0 才代表
    -- 帧真正被展示过; 该属性非零前任何 screenshot 都必失败。
    if not (mp.get_property_bool('vo-configured', false)
            and ((mp.get_property_number('estimated-vf-fps', 0) or 0) > 0
                or (mp.get_property_bool('pause', false)
                    and mp.get_property('time-pos') ~= nil))) then
        if os.time() >= deadline then
            pending = pending - 1
            mp.osd_message('截图失败：等待视频出帧超时（' .. tostring(o.window) .. 's），已放弃', 3)
            mp.msg.warn('screenshot-smart: 等待 vo-configured 超时')
            return
        end
        if o.show_waiting == 'yes' and (attempt or 0) == 0 then
            mp.osd_message('等待视频出帧，截图将自动完成…', 1.5)
        end
        mp.add_timeout(math.max(0.1, tonumber(o.interval) or 0.5), function()
            if mp.get_property('path') then
                take(target, extra, deadline, (attempt or 0) + 1)
            else
                pending = pending - 1
            end
        end)
        return
    end

    -- VO 已配置: 尝试真实截图
    local argv = { 'screenshot' }
    if target and target ~= '' then
        argv[#argv + 1] = target
        if extra and extra ~= '' then argv[#argv + 1] = extra end
    end
    local ok, err = mp.command_native(argv)
    if ok then
        pending = pending - 1
        mp.msg.info(('screenshot-smart: 第 %d 次尝试成功'):format(attempt or 1))
        return
    end

    if os.time() >= deadline then
        pending = pending - 1
        mp.osd_message('截图失败：视频尚未出帧，已放弃（详见终端日志）', 3)
        mp.msg.warn('screenshot-smart: 重试窗口耗尽, 最后错误: ' .. tostring(err))
        return
    end
    mp.msg.warn(('screenshot-smart: 第 %d 次尝试失败: %s'):format(attempt or 1, tostring(err)))
    mp.add_timeout(math.max(0.1, tonumber(o.interval) or 0.5), function()
        if mp.get_property('path') then
            take(target, extra, deadline, (attempt or 0) + 1)
        else
            pending = pending - 1
        end
    end)
end

mp.register_script_message('take', function(target, extra)
    if pending > 0 then
        -- 已有一轮在等待：丢弃新触发（连按不叠加），给一次轻提示
        mp.osd_message('截图重试已在进行中', 1)
        return
    end
    pending = pending + 1
    take(target, extra, os.time() + math.max(1, tonumber(o.window) or 20), 0)
end)
