-- webdav-browser.lua - WebDAV 目录浏览与播放 (路线图 Phase 7)
--
-- 依赖 network-browser/webdav_client.py (纯标准库) 做 PROPFIND 目录枚举。
-- 安全口径 (路线图 11.4):
--   TLS 校验默认开启 (conf verify_tls=no 才跳过, 必须显式);
--   凭据经 per-file http-header-fields 传给 mpv, 不进 URL/播放历史/日志;
--   Python 侧拒绝跨主机重定向, 防止 Authorization 头外泄。
--
-- 凭据文件: files/webdav-credentials.txt (第一行 user:password, files/ 已 gitignore)。
-- 入口: CTRL+ALT+e; 配置见 script-opts/webdav_browser.conf。

local mp = require 'mp'
local msg = require 'mp.msg'
local utils = require 'mp.utils'
local opts = require 'mp.options'

local o = {
    server_url = '',          -- 必填, 如 https://dav.example.com/webdav
    verify_tls = 'yes',       -- no = 跳过证书校验 (不推荐, 仅诊断)
    credentials_file = '~~/files/webdav-credentials.txt',
    python = '',              -- 留空自动: Windows=python, 其他=python3
}
opts.read_options(o, 'webdav_browser')

local IS_WINDOWS = mp.get_property('platform') == 'windows'
    or (package.config or ''):sub(1, 1) == '\\'
local PYTHON = o.python ~= '' and o.python or (IS_WINDOWS and 'python' or 'python3')
-- uosc 探测: 脚本先于 uosc 加载, 广播到达时监听器未注册, 载入时快照必误报;
-- 改为点击时同步查询 (见 online-download.lua 同款注释)
-- uosc 探测: uosc 在自身载入时广播一次 uosc-version; 本脚本载入即注册监听。
-- 注意不能用 mp.get_script_names (mpv 0.41 Lua API 不存在, 实机验证)。
local uosc_available = false
mp.register_script_message('uosc-version', function() uosc_available = true end)
local function uosc_present()
    if uosc_available then return true end
    -- 广播存在载入顺序竞态 (晚于 uosc 载入的脚本收不到一次性广播); uosc 载入时
    -- 会无条件写入 dock-animation-mode (main.lua:1400), 以此做确定性判活。
    if mp.get_property_native('user-data/uosc/dock-animation-mode') ~= nil then
        uosc_available = true
        return true
    end
    return false
end


local credentials_file = mp.command_native({'expand-path', o.credentials_file})
local client_script = mp.command_native({'expand-path', '~~/network-browser/webdav_client.py'})
local conf_dir = mp.command_native({'expand-path', '~~/script-opts'})
local current_path = '/'
local busy = false
local open_browse   -- 前向声明: 向导保存后会跳转浏览 (定义在下方)
local open_config_guide

local function sanitize_url(raw)
    local url = tostring(raw or ''):gsub('^%s+', ''):gsub('%s+$', '')
    if url == '' or #url > 2048 then return nil end
    if not url:match('^https?://[%w%.%-]+') then return nil end
    return url
end

local function osd(message, duration)
    mp.osd_message(message, duration or 2)
end

local function publish(state)
    mp.set_property_native('user-data/webdav-browser', state)
end

local function format_size(size)
    if not size then return '' end
    if size >= 1073741824 then return ('%.1fG'):format(size / 1073741824) end
    if size >= 1048576 then return ('%.1fM'):format(size / 1048576) end
    if size >= 1024 then return ('%.0fK'):format(size / 1024) end
    return tostring(size) .. 'B'
end

local function fetch_listing(path)
    if o.server_url == '' then
        return nil, '未配置服务器: 在 script-opts/webdav_browser.conf 填 server_url'
    end
    local argv = {
        PYTHON, client_script, 'list',
        '--url', o.server_url,
        '--path', path,
        '--credentials-file', credentials_file,
    }
    if o.verify_tls == 'no' then
        argv[#argv + 1] = '--no-verify-tls'
    end
    local result = mp.command_native({
        name = 'subprocess', playback_only = false,
        capture_stdout = true, capture_stderr = true, args = argv,
    })
    if type(result) ~= 'table' or tonumber(result.status) ~= 0 then
        local err = type(result) == 'table' and result.stdout or ''
        err = err:match('ERROR (.+)') or 'PROPFIND 失败 (详见终端)'
        return nil, err
    end
    local ok, data = pcall(utils.parse_json, result.stdout or '')
    if not ok or type(data) ~= 'table' then
        return nil, '目录响应解析失败'
    end
    return data, nil
end

-- 媒体后缀白名单: 只给可播放项, 其余仍列出但置灰
local MEDIA_EXT = {
    video = {mp4 = true, mkv = true, avi = true, mov = true, flv = true, wmv = true,
             ts = true, m2ts = true, webm = true, ogv = true},
    audio = {mp3 = true, flac = true, m4a = true, aac = true, ogg = true, opus = true,
             wav = true, ape = true, wv = true, dsf = true},
}

local function media_kind(name)
    local ext = name:lower():match('%.([%w]+)$') or ''
    if MEDIA_EXT.video[ext] then return 'video' end
    if MEDIA_EXT.audio[ext] then return 'audio' end
    return nil
end

local function play_entry(entry, auth)
    -- URL 不含凭据; Authorization 经 per-file options 传给 mpv (不污染全局属性,
    -- 不出现在播放历史里, 播放器崩溃也不会遗留全局状态)
    local full_url = o.server_url .. entry.path
    mp.commandv('loadfile', full_url, 'replace',
        'options=http-header-fields=Authorization:' .. auth)
    osd(('播放: %s'):format(entry.name), 2)
    publish({last_played = entry.name, server = o.server_url})
end

local function open_folder(path)
    local argv
    if IS_WINDOWS then
        argv = {'explorer', path}
    elseif mp.get_property('platform') == 'darwin' then
        argv = {'open', path}
    else
        argv = {'xdg-open', path}
    end
    mp.command_native({name = 'subprocess', playback_only = false, args = argv})
end

-- ---------------- 菜单内向导 (逐项 input.get, 自动持久化) ----------------
local input_loaded, input = pcall(require, 'mp.input')
local persistence = dofile(mp.command_native({'expand-path', '~~/script-modules/yaozhi-persistence.lua'}))
local conf_path = mp.command_native({'expand-path', '~~/script-opts/webdav_browser.conf'})

local function save_wizard(url, user, password)
    o.server_url = url
    if persistence.update_options(conf_path, {server_url = url}) then
        osd('WebDAV 服务器已保存', 2)
    else
        msg.warn('WebDAV server_url 持久化失败, 本次会话仍可用')
    end
    local f = io.open(credentials_file, 'w')
    if f then
        f:write(user .. ':' .. password .. '\n')
        f:close()
        osd('凭据已写入 files/webdav-credentials.txt', 2)
    else
        msg.warn('凭据文件写入失败: ' .. credentials_file)
    end
    publish({configured = true, server = url})
end

local function wizard_start()
    if not input_loaded then
        osd('文本输入不可用 (需 mpv 0.38+); 请手改 script-opts/webdav_browser.conf', 4)
        return
    end
    local answers = {}
    local steps = {
        {key = 'url', prompt = 'WebDAV 服务器地址 (如 https://dav.example.com/dav):',
            default = o.server_url ~= '' and o.server_url or nil},
        {key = 'user', prompt = '用户名 (匿名可留空):'},
        {key = 'password', prompt = '密码 (明文回显, 存入凭据文件):'},
    }
    local index = 0
    local function next_step()
        index = index + 1
        local step = steps[index]
        if not step then
            local url = sanitize_url(answers.url)
            if not url then
                osd('服务器地址无效 (需 http/https), 向导取消', 3)
                return
            end
            save_wizard(url, answers.user or '', answers.password or '')
            open_browse(false)
            return
        end
        mp.commandv('script-message-to', 'console', 'disable')
        input.get({
            prompt = step.prompt,
            default_text = step.default or answers[step.key] or '',
            submit = function(text)
                input.terminate()
                answers[step.key] = tostring(text or '')
                next_step()
            end,
        })
    end
    next_step()
end

open_config_guide = function(update)
    if not uosc_present() then
        osd('WebDAV 未配置: 在 script-opts/webdav_browser.conf 填 server_url', 3)
        return
    end
    local conf_dir = mp.command_native({'expand-path', '~~/script-opts'})
    mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
        utils.format_json({
            type = 'webdav_guide', title = 'WebDAV 未配置',
            search_style = 'disabled',
            footnote = '配置完成后重新点击即可浏览',
            items = {
                {title = '添加服务器（向导）', hint = '逐项输入 地址/用户名/密码, 自动保存',
                    value = {'script-message-to', 'webdav_browser', 'wizard'}},
                {title = '', selectable = false, muted = true},
                {title = '第 1 步: 填服务器地址', hint = 'script-opts/webdav_browser.conf 的 server_url',
                    selectable = false, muted = true},
                {title = '第 2 步: 放凭据', hint = 'files/webdav-credentials.txt 第一行 user:password',
                    selectable = false, muted = true},
                {title = '', selectable = false, muted = true},
                {title = '打开配置目录', hint = conf_dir,
                    value = {'script-message-to', 'webdav_browser', 'open-config-dir'}},
                {title = '重新检查并浏览', keep_open = true,
                    value = {'script-message-to', 'webdav_browser', 'browse-start'}},
            },
        }))
end

open_browse = function(update)
    if o.server_url == '' then
        open_config_guide(update)
        return
    end
    if busy then return end
    busy = true
    publish({browsing = true, path = current_path})
    mp.add_timeout(0, function()
        local data, err = fetch_listing(current_path)
        busy = false
        if not data then
            osd('WebDAV: ' .. tostring(err), 4)
            publish({browsing = false, error = err})
            return
        end
        publish({browsing = false, path = current_path, count = data.count})
        local items = {}
        if current_path ~= '/' then
            items[#items + 1] = {title = '.. 上级目录', hint = '返回上一层',
                value = {'script-message-to', 'webdav_browser', 'browse',
                         (current_path:match('^(.*/)[^/]+/?$') or '/')}}
        end
        for _, entry in ipairs(data.entries or {}) do
            local name = entry.name
            if entry.is_dir then
                items[#items + 1] = {title = name, hint = '目录',
                    value = {'script-message-to', 'webdav_browser', 'browse',
                             entry.path .. '/'}}
            else
                local kind = media_kind(name)
                items[#items + 1] = {title = name,
                    hint = kind and format_size(entry.size) or (format_size(entry.size) .. ' · 非媒体'),
                    muted = kind == nil,
                    selectable = kind ~= nil,
                    value = {'script-message-to', 'webdav_browser', 'play',
                             name, tostring(data.auth or '')}}
            end
        end
        if #items == 0 then
            items[#items + 1] = {title = '(空目录)', selectable = false, muted = true}
        end
        if uosc_present() then
            mp.commandv('script-message-to', 'uosc', update and 'update-menu' or 'open-menu',
                utils.format_json({
                    type = 'webdav_browser', title = 'WebDAV · ' .. current_path,
                    items = items, search_style = 'disabled',
                    footnote = 'TLS 校验: ' .. (o.verify_tls == 'no' and '关闭 (不推荐)' or '开启'),
                }))
        else
            osd('WebDAV 浏览需要 uosc 界面', 2)
        end
    end)
end

mp.register_script_message('open-config-dir', function() open_folder(conf_dir) end)
mp.register_script_message('browse-start', function() open_browse(false) end)
mp.register_script_message('browse', function(path)
    current_path = tostring(path or '/')
    if current_path == '' then current_path = '/' end
    open_browse(true)
end)

mp.register_script_message('play', function(name, auth)
    -- 从菜单点击播放: 重新枚举当前目录找到对应条目 (避免把 URL/凭据塞进菜单 JSON 的哈希)
    local data, err = fetch_listing(current_path)
    if not data then
        osd('WebDAV: ' .. tostring(err), 3)
        return
    end
    for _, entry in ipairs(data.entries or {}) do
        if entry.name == name and not entry.is_dir then
            play_entry(entry, tostring(auth or ''))
            return
        end
    end
    osd('文件已不存在: ' .. tostring(name), 2)
end)

mp.add_key_binding(nil, 'browse', function() open_browse(false) end)  -- input.conf: CTRL+ALT+e

publish({browsing = false})
