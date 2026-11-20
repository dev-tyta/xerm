// System Monitor: RAM readout + "what is slowing the PC" culprit. Reads the xerm daemon's file in $XDG_RUNTIME_DIR.
const Applet = imports.ui.applet;
const PopupMenu = imports.ui.popupMenu;
const GLib = imports.gi.GLib;
const Mainloop = imports.mainloop;

const FILE = (GLib.getenv("XDG_RUNTIME_DIR") || "/tmp") + "/xerm-sysmon.json";
const KIND = { memory: "RAM", cpu: "CPU", disk: "Disk" };

function SysMon(metadata, orientation, panel_height, instance_id) {
    this._init(metadata, orientation, panel_height, instance_id);
}

SysMon.prototype = {
    __proto__: Applet.TextApplet.prototype,

    _init: function(metadata, orientation, panel_height, instance_id) {
        Applet.TextApplet.prototype._init.call(this, orientation, panel_height, instance_id);
        this._d = null;
        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menuManager.addMenu(this.menu);
        this.set_applet_label("RAM …");
        this._loop();
    },

    _read: function() {
        try {
            let [ok, bytes] = GLib.file_get_contents(FILE);
            if (!ok) return null;
            let d = JSON.parse(imports.byteArray.toString(bytes));
            return (GLib.get_real_time() / 1e6 - d.ts > 75) ? null : d;
        } catch (e) { return null; }
    },

    _loop: function() {
        this._d = this._read();
        this._render();
        this._t = Mainloop.timeout_add_seconds(4, () => { this._loop(); return false; });
    },

    _render: function() {
        let d = this._d;
        if (!d) { this.set_applet_label("RAM ○"); this.actor.style = "color:#8493a5;"; return; }
        let m = d.mem, gb = (m.used_mb / 1024).toFixed(1);
        if (d.slow) {
            this.set_applet_label("⚠ " + d.slow.who + " · " + KIND[d.slow.kind]);
            this.actor.style = "color:#ff6b5e;";
            this.set_applet_tooltip(d.slow.detail);
        } else {
            let hot = m.avail_mb < m.total_mb * 0.2;
            this.set_applet_label("RAM " + gb + "G");
            this.actor.style = "color:" + (hot ? "#f2b84b" : "#d7dde5") + ";";
            this.set_applet_tooltip(m.used_mb + " of " + m.total_mb + " MB used · " + m.swap_used_mb + " MB swapped");
        }
    },

    // A sparkline from a list of percentages: eight block heights, drawn as text (no canvas, no cost).
    _spark: function(vals, width) {
        const B = "▁▂▃▄▅▆▇█";
        if (!vals || !vals.length) return "";
        let v = vals.slice(-width), step = Math.max(1, Math.ceil(v.length / width));
        let out = "";
        for (let i = 0; i < v.length; i += step) {
            let seg = v.slice(i, i + step), m = Math.max.apply(null, seg);
            out += B[Math.min(7, Math.max(0, Math.floor(m / 12.5)))];
        }
        return out;
    },

    _graph: function(label, vals, color) {
        if (!vals || vals.length < 2) return;
        let now = vals[vals.length - 1], hi = Math.max.apply(null, vals);
        this._row(label + "  " + this._spark(vals, 60) + "   now " + now + "%  ·  peak " + hi + "%  (last " + Math.round(vals.length / 3) + " min)", "font-family:monospace; color:" + color + ";");
    },

    _row: function(text, style) {
        let it = new PopupMenu.PopupMenuItem(text, { reactive: false });
        if (style) it.label.style = style;
        this.menu.addMenuItem(it);
    },

    on_applet_clicked: function() {
        this._d = this._read();
        this.menu.removeAll();
        let d = this._d;
        if (!d) { this._row("xerm is not running"); this.menu.toggle(); return; }
        let m = d.mem;
        if (d.slow) this._row("⚠ Slowing the PC: " + d.slow.detail, "color:#ff6b5e; font-weight:bold;");
        else this._row("✔ Nothing is slowing the PC down", "color:#4cc38a;");
        this._row("RAM " + m.used_mb + " / " + m.total_mb + " MB (" + m.pct + "%)   ·   swap " + m.swap_used_mb + " MB   ·   CPU " + d.cpu_pct + "%");
        this._row("Pressure (10s): memory " + d.psi.mem.toFixed(0) + "%  cpu " + d.psi.cpu.toFixed(0) + "%  disk " + d.psi.io.toFixed(0) + "%");
        if (d.history) {
            this._graph("RAM", d.history.mem, m.pct >= 85 ? "#ff6b5e" : (m.pct >= 70 ? "#f2b84b" : "#4cc38a"));
            this._graph("CPU", d.history.cpu, d.cpu_pct >= 85 ? "#ff6b5e" : "#5aa9ff");
        }
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._row("Most memory", "font-weight:bold;");
        d.top_mem.forEach(g => this._row("   " + g.name + "   " + g.mb + " MB" + (g.n > 1 ? "  (" + g.n + " procs)" : "")));
        if (d.top_cpu.length) {
            this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
            this._row("Most CPU", "font-weight:bold;");
            d.top_cpu.forEach(g => this._row("   " + g.name + "   " + g.pct + "%"));
        }
        this.menu.toggle();
    },

    on_applet_removed_from_panel: function() { if (this._t) Mainloop.source_remove(this._t); }
};

function main(metadata, orientation, panel_height, instance_id) {
    return new SysMon(metadata, orientation, panel_height, instance_id);
}
