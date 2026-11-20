// xerm status: the panel item for the xerm daemon. Shows only what matters: agents that need you, agents
// that are working, and the account's 5-hour limit once it is getting close. Reads the small file the
// daemon keeps in $XDG_RUNTIME_DIR (rewritten at least every 10 s); a stale file means xerm is not running.
const Applet = imports.ui.applet;
const PopupMenu = imports.ui.popupMenu;
const GLib = imports.gi.GLib;
const Mainloop = imports.mainloop;
const Util = imports.misc.util;

const RUN = GLib.getenv("XDG_RUNTIME_DIR") || "/tmp";
const STATUS_FILE = RUN + "/xerm-status.json";
const XERM = GLib.get_home_dir() + "/.local/bin/xerm";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const COLOR = { waiting: "#f2b84b", working: "#5aa9ff", done: "#4cc38a", off: "#8493a5", limit: "#ff7a70" };
const STALE_SECONDS = 25;

function XermStatus(metadata, orientation, panel_height, instance_id) {
    this._init(metadata, orientation, panel_height, instance_id);
}

XermStatus.prototype = {
    __proto__: Applet.TextIconApplet.prototype,

    _init: function(metadata, orientation, panel_height, instance_id) {
        Applet.TextIconApplet.prototype._init.call(this, orientation, panel_height, instance_id);
        this.set_applet_icon_name("xerm");  // the xerm logo from the icon theme
        this._frame = 0;
        this._data = null;
        this._pulse = false;
        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menuManager.addMenu(this.menu);
        this.set_applet_label("xerm …");
        this._readLoop();
        this._animLoop();
    },

    _read: function() {
        try {
            let [ok, bytes] = GLib.file_get_contents(STATUS_FILE);
            if (!ok) return null;
            let d = JSON.parse(imports.byteArray.toString(bytes));
            if (GLib.get_real_time() / 1e6 - d.ts > STALE_SECONDS) return null;
            return d;
        } catch (e) {
            return null;
        }
    },

    _readLoop: function() {
        this._data = this._read();
        this._render();
        this._t1 = Mainloop.timeout_add_seconds(2, () => { this._readLoop(); return false; });
    },

    _animLoop: function() {
        this._frame++;
        let c = this._data ? this._data.counts : {};
        if (c.waiting) this._pulse = !this._pulse;
        if (c.working || c.waiting) this._render();
        this._t2 = Mainloop.timeout_add(c.waiting ? 600 : 300, () => { this._animLoop(); return false; });
    },

    _limit: function(d) {
        // the account limit only deserves a place on the bar once it is close
        let a = d.account;
        return a && a.five_hour_pct >= 80 ? "  ·  5h " + Math.round(a.five_hour_pct) + "%" : "";
    },

    _render: function() {
        let d = this._data;
        if (!d) {
            this.set_applet_label("xerm ○");
            this.actor.style = "color:" + COLOR.off + ";";
            this.set_applet_tooltip("xerm is not running");
            return;
        }
        let c = d.counts || {};
        let w = c.working || 0, a = c.waiting || 0;
        let text, color;
        if (a) {
            text = (this._pulse ? "⚠" : "●") + " " + a + " need" + (a == 1 ? "s" : "") + " you" + (w ? "  ·  ▶ " + w : "");
            color = COLOR.waiting;
        } else if (w) {
            text = SPIN[this._frame % SPIN.length] + " " + w + " working";
            color = COLOR.working;
        } else {
            let fin = (d.sessions || []).filter(s => s.status == "done").length;
            let idle = (d.sessions || []).length;
            text = fin ? "✔ " + fin + " finished" : (idle ? "✔ " + idle + " open" : "xerm · idle");
            color = COLOR.done;
        }
        let lim = this._limit(d);
        if (lim) {
            text += lim;
            if (d.account.five_hour_pct >= 90 && !a) color = COLOR.limit;
        }
        if (d.vpn) text += "  ·  VPN " + d.vpn;
        this.set_applet_label(text);
        this.actor.style = "color:" + color + "; font-weight: bold;";
        let tip = "xerm";
        if (d.vpn) tip += "\nVPN connected: " + d.vpn;
        if (d.account) tip += "\n" + d.account.name + ": 5h limit " + Math.round(d.account.five_hour_pct) + "%";
        this.set_applet_tooltip(tip);
    },

    _open: function(sid) {
        let args = [XERM, "focus"];
        if (sid && /^[A-Za-z0-9._-]+$/.test(sid)) args.push("--agent", sid);
        Util.spawn(args);
    },

    _buildMenu: function() {
        this.menu.removeAll();
        let d = this._data;
        if (!d) {
            this.menu.addMenuItem(new PopupMenu.PopupMenuItem("xerm is not running", { reactive: false }));
            let start = new PopupMenu.PopupMenuItem("Start it");
            start.connect("activate", () => Util.spawnCommandLine("systemctl --user start xerm.service"));
            this.menu.addMenuItem(start);
            return;
        }
        let list = d.sessions || [];
        if (!list.length)
            this.menu.addMenuItem(new PopupMenu.PopupMenuItem("No agents are running", { reactive: false }));
        let ago = (sec) => sec >= 3600 ? Math.floor(sec / 3600) + "h ago" : (sec >= 60 ? Math.floor(sec / 60) + "m ago" : "just now");
        let groups = [["waiting", "Needs you", "⚠", COLOR.waiting], ["working", "Working", "▶", COLOR.working],
                      ["done", "Finished", "✔", COLOR.done], ["idle", "Open, no task yet", "·", COLOR.off]];
        groups.forEach(g => {
            let rows = list.filter(s => s.status == g[0]);
            if (!rows.length) return;
            this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem(g[1]));
            rows.forEach(s => {
                let note = "";
                if (g[0] == "working" || g[0] == "waiting")
                    note = s.subagents ? s.subagents + " background agent" + (s.subagents == 1 ? "" : "s") : (s.doing ? s.doing.substring(0, 42) : "");
                else
                    note = ago(s.age || 0);
                let item = new PopupMenu.PopupMenuItem(g[2] + "  " + s.project + (note ? "  —  " + note : ""));
                item.label.style = "color:" + g[3] + ";";
                item.connect("activate", () => this._open(s.sid));
                this.menu.addMenuItem(item);
            });
        });
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        if (d.account) {
            let m = Math.floor((d.account.resets_in || 0) / 60);
            let reset = m > 0 ? "  ·  resets in " + (m >= 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m + "m") : "";
            this.menu.addMenuItem(new PopupMenu.PopupMenuItem(d.account.name + "  ·  5h limit " + Math.round(d.account.five_hour_pct) + "%" + reset, { reactive: false }));
        }
        let open = new PopupMenu.PopupMenuItem("Open xerm");
        open.connect("activate", () => this._open(""));
        this.menu.addMenuItem(open);
    },

    on_applet_clicked: function() {
        this._data = this._read();
        this._buildMenu();
        this.menu.toggle();
    },

    on_applet_removed_from_panel: function() {
        if (this._t1) Mainloop.source_remove(this._t1);
        if (this._t2) Mainloop.source_remove(this._t2);
    }
};

function main(metadata, orientation, panel_height, instance_id) {
    return new XermStatus(metadata, orientation, panel_height, instance_id);
}
