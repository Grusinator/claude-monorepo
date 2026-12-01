// FlockFence collar enclosure: parametric, OpenSCAD 2021+.
//
// Parts (pick one with -D part="..." or the Customizer):
//   top_base     electronics pod body (sits on top of the neck)
//   top_lid      lid with solar panel recess + GNSS window
//   bottom_base  battery pod (sits at the throat; electrode holes only with electrodes=true)
//   bottom_lid   lid for the bottom pod
//   gasket_top, gasket_bottom   optional TPU gaskets (instead of 2 mm O-ring cord)
//   assembly     preview of everything (not for printing)
//
// Lids close with 6x M3x25 screws from the UNDERSIDE into M3 heat-set inserts in the lid bosses,
// so the solar panel can cover the whole lid top and nothing on top needs sealing.
//
// Export all STLs: powershell -File hardware/enclosure/export.ps1
// Print settings: hardware/enclosure/PRINTING.md
//
// MEASURE YOUR PARTS and set the parameters below. Everything else follows.

part = "assembly"; // [top_base, top_lid, bottom_base, bottom_lid, gasket_top, gasket_bottom, assembly]
// Numeric alternative for command-line export (no shell quoting issues): -D part_index=0..5
part_index = -1; // [-1:5]
PARTS = ["top_base", "top_lid", "bottom_base", "bottom_lid", "gasket_top", "gasket_bottom"];
sel = part_index >= 0 ? PARTS[part_index] : part;

/* [Solar panel] */
panel_l = 115;     // along the strap
panel_w = 85;      // along the neck
panel_t = 2.6;     // panel thickness (ETFE panels are ~2.5-3 mm)
panel_recess = 2.0;
gnss_window = 30;  // panel-free area at one end of the lid for the GNSS patch antenna

/* [Top pod (electronics)] */
top_h = 30;               // body height incl. floor
top_min_inner_l = 100;    // RAK stack + charger + buzzer
top_min_inner_w = 62;

/* [Bottom pod (battery + pulse)] */
bot_inner_l = 84;   // 1S2P 18650 pack ~72 mm + perfboard/HV module beside it
bot_inner_w = 52;
bot_h = 32;
electrodes = false; // true only for the Sound + Stimulus option (adds holes + potting cups)
electrode_spacing = 40;
electrode_d = 5.3;  // M5 clearance

/* [Strap] */
strap_w = 38;       // 1.5" webbing
strap_t = 3.0;      // webbing thickness

/* [Walls and fasteners] */
wall = 4.0;         // thick enough for a centred O-ring groove
floor_t = 2.4;
lid_t = 4.0;
corner_r = 6;
neck_r = 160;       // concave underside radius (0 = flat)
concave_depth = 3;
insert_d = 4.2;     // M3 heat-set insert hole (inserts M3 x 5 mm long go into the LID)
insert_depth = 5;
screw_d = 3.4;
screw_head_d = 6.2;
screw_len = 25;     // M3x25 screws from the UNDERSIDE up into the lid (panel side stays closed)
lid_boss_h = 4;     // lid bosses reach down into the pod and meet the body bosses
groove_w = 2.2;     // for 2 mm cord
groove_d = 1.5;
gland_d = 12.5;     // M12 / PG7 cable gland
rim = 3;            // lid border around the panel

$fn = 48;
eps = 0.01;

// ------------------------------------------------------------------ derived sizes
top_l = max(panel_l + gnss_window + 2 * rim, top_min_inner_l + 2 * wall);
top_w = max(panel_w + 2 * rim, top_min_inner_w + 2 * wall);
bot_l = bot_inner_l + 2 * wall;
bot_w = bot_inner_w + 2 * wall;
floor_total = floor_t + (neck_r > 0 ? concave_depth : 0);

echo(str("Top pod outer: ", top_l, " x ", top_w, " x ", top_h + lid_t, " mm"));
assert(lid_t + lid_boss_h - panel_recess > insert_depth, "lid too thin for the inserts");
echo(str("Bottom pod outer: ", bot_l, " x ", bot_w, " x ", bot_h + lid_t, " mm"));

// ------------------------------------------------------------------ helpers
module rbox(l, w, h, r) {
    hull() for (x = [r, l - r]) for (y = [r, w - r]) translate([x, y, 0]) cylinder(r = r, h = h);
}

// 6 screw positions: 4 corners + middle of the long sides
function screw_pos(l, w) = let(i = wall + 3.5) [
    [i, i], [l - i, i], [i, w - i], [l - i, w - i], [l / 2, i], [l / 2, w - i]
];

module oring_groove(l, w, h) {
    // ring centred on the wall top
    o = (wall - groove_w) / 2;
    translate([0, 0, h - groove_d])
        difference() {
            translate([o, o, 0]) rbox(l - 2 * o, w - 2 * o, groove_d + eps, corner_r - o);
            translate([o + groove_w, o + groove_w, -eps])
                rbox(l - 2 * (o + groove_w), w - 2 * (o + groove_w), groove_d + 3 * eps, corner_r - o - groove_w);
        }
}

module strap_block(w) {
    // a loop on each short end; the strap passes through along X
    bw = strap_w + 12;
    bh = strap_t + 6;
    difference() {
        translate([0, (w - bw) / 2, 0]) rbox(14, bw, bh, 3);
        translate([-eps, (w - strap_w - 2) / 2, 2.5]) cube([14 + 2 * eps, strap_w + 2, strap_t + 1]);
    }
}

module concave_cut(l, w) {
    if (neck_r > 0)
        translate([l / 2, -1, concave_depth - neck_r]) rotate([-90, 0, 0]) cylinder(r = neck_r, h = w + 2, $fn = 180);
}

// height of the (concave) underside at x, for a pod of length l
function under_z(x, l) = neck_r > 0
    ? max(0, concave_depth - neck_r + sqrt(max(0, neck_r * neck_r - (x - l / 2) * (x - l / 2))))
    : 0;

module pod_shell(l, w, h) {
    difference() {
        union() {
            rbox(l, w, h, corner_r);
            translate([-12, 0, 0]) strap_block(w);
            translate([l - 2, 0, 0]) strap_block(w);
        }
        // cavity
        translate([wall, wall, floor_total]) rbox(l - 2 * wall, w - 2 * wall, h, corner_r - wall / 2);
        oring_groove(l, w, h);
        translate([-12, 0, 0]) concave_cut(l + 24, w);  // also shapes the strap blocks
        // cable gland on a long side, near one end
        translate([l - 22, -eps, floor_total + gland_d / 2 + 2]) rotate([-90, 0, 0]) cylinder(d = gland_d, h = wall + 2);
    }
}

module pod_body(l, w, h) {
    // screw-head seat height so the tip ends 4 mm into the lid insert (insert starts at h - lid_boss_h)
    seat = h - lid_boss_h + 4 - screw_len;
    assert(seat >= concave_depth + 1, "screw_len too long for this pod height");
    difference() {
        union() {
            pod_shell(l, w, h);
            // solid bosses from the underside up to h - lid_boss_h, clipped to the outer shape
            intersection() {
                for (p = screw_pos(l, w)) translate([p[0], p[1], 0]) cylinder(d = 7.5, h = h - lid_boss_h);
                difference() {
                    rbox(l, w, h, corner_r);
                    translate([-12, 0, 0]) concave_cut(l + 24, w);
                }
            }
        }
        for (p = screw_pos(l, w)) translate([p[0], p[1], -1]) {
            cylinder(d = screw_d, h = h + 2);
            cylinder(d = screw_head_d, h = seat + 1);  // counterbore from below
        }
    }
}

module lid_plate(l, w) {
    // no holes on top: screws come from below into inserts in these bosses
    rbox(l, w, lid_t, corner_r);
    for (p = screw_pos(l, w)) translate([p[0], p[1], -lid_boss_h])
        difference() {
            cylinder(d = 7.5, h = lid_boss_h + eps);
            translate([0, 0, -eps]) cylinder(d = insert_d, h = insert_depth);
        }
}

// ------------------------------------------------------------------ parts
module top_base() {
    difference() {
        pod_body(top_l, top_w, top_h);
        // buzzer window: 1 mm skin in the long wall, buzzer glued behind it (stays sealed)
        translate([top_l / 2 - 9, top_w - wall - eps, floor_total + 4]) cube([18, wall - 1.0, 18]);
    }
    // RAK19007 cradle rails (30 x 60 mm board; foam tape if yours differs)
    rail_gap = 30.6;
    for (y = [(top_w - rail_gap) / 2 - 1.6, (top_w + rail_gap) / 2])
        translate([wall + 12, y, floor_total - eps]) cube([60, 1.6, 4]);
}

module top_lid() {
    difference() {
        lid_plate(top_l, top_w);
        // panel recess at the end away from the GNSS window
        translate([top_l - rim - panel_l - 0.3, (top_w - panel_w) / 2 - 0.3, lid_t - panel_recess])
            cube([panel_l + 0.6, panel_w + 0.6, panel_recess + 1]);
        // panel lead-through (seal with sealant)
        translate([top_l - rim - panel_l + 8, top_w / 2, -eps]) cylinder(d = 4, h = lid_t);
        // GNSS window marker (engraved)
        translate([rim + gnss_window / 2, top_w / 2, lid_t - 0.6])
            linear_extrude(1) text("GNSS", size = 6, halign = "center", valign = "center");
        // thin the lid over the GNSS patch from below (1.6 mm left): less plastic in the RF path
        translate([rim + 2, top_w / 2 - 15, -eps]) cube([gnss_window - 4, 30, lid_t - 1.6]);
    }
}

module bottom_base() {
    difference() {
        pod_body(bot_l, bot_w, bot_h);
        // electrodes through the skin-side floor (Stimulus option only: no holes = no leak path)
        if (electrodes)
            for (s = [-1, 1]) translate([bot_l / 2 + s * electrode_spacing / 2, bot_w / 2, -1])
                cylinder(d = electrode_d, h = floor_total + 10);
    }
    if (electrodes) {
        // potting cups around the electrodes (fill with silicone after fitting)
        for (s = [-1, 1]) translate([bot_l / 2 + s * electrode_spacing / 2, bot_w / 2, floor_total - eps])
            difference() {
                cylinder(d = 16, h = 7);
                translate([0, 0, -1]) cylinder(d = 12, h = 9);
            }
        // divider between electrode cups (creepage barrier, HV)
        translate([bot_l / 2 - 1, bot_w / 2 - 10, floor_total - eps]) cube([2, 20, 9]);
    }
}

module bottom_lid() { lid_plate(bot_l, bot_w); }

module gasket(l, w) {
    o = (wall - groove_w) / 2 + 0.15;
    difference() {
        translate([o, o, 0]) rbox(l - 2 * o, w - 2 * o, 2.0, corner_r - o);
        translate([o + groove_w - 0.3, o + groove_w - 0.3, -eps])
            rbox(l - 2 * (o + groove_w - 0.3), w - 2 * (o + groove_w - 0.3), 2.1, corner_r - o - groove_w);
    }
}

// ------------------------------------------------------------------ selector
if (sel == "top_base") top_base();
else if (sel == "top_lid") top_lid();
else if (sel == "bottom_base") bottom_base();
else if (sel == "bottom_lid") bottom_lid();
else if (sel == "gasket_top") gasket(top_l, top_w);
else if (sel == "gasket_bottom") gasket(bot_l, bot_w);
else {
    color("DarkSlateGray") top_base();
    color("DimGray", 0.8) translate([0, 0, top_h + 15]) top_lid();
    color("SteelBlue", 0.7) translate([top_l - rim - panel_l, (top_w - panel_w) / 2, top_h + 15 + lid_t + 5])
        cube([panel_l, panel_w, panel_t]);
    translate([0, top_w + 40, 0]) {
        color("DarkSlateGray") bottom_base();
        color("DimGray", 0.8) translate([0, 0, bot_h + 15]) bottom_lid();
    }
}
