// ABOUTME: The colors of the window, for the light and the dark mode of the desktop.
// ABOUTME: Text colors keep a contrast of at least 4.5 to the glass behind them.
pragma Singleton
import QtQuick

QtObject {
    readonly property SystemPalette system: SystemPalette {}
    // Some desktops report no color scheme. Their window color then tells the mode.
    readonly property bool dark: Application.styleHints.colorScheme === Qt.ColorScheme.Unknown
        ? system.window.hslLightness < 0.5
        : Application.styleHints.colorScheme === Qt.ColorScheme.Dark
    // Qt's software renderer runs no shaders. The glass is then a plain translucent surface.
    // A person who asks the desktop for more contrast gets the same plain surfaces.
    readonly property bool shaders: GraphicsInfo.api !== GraphicsInfo.Software && !contrast
    property bool contrast: false

    // The main window sets this from the desktop. Then each change is immediate.
    property bool still: false
    readonly property int quick: still ? 0 : 140
    readonly property int normal: still ? 0 : 260
    readonly property int slow: still ? 0 : 700

    readonly property color text: dark ? "#f5f5f7" : "#1d1d1f"
    readonly property color secondaryText: dark ? "#c7c7cf" : "#48484d"
    readonly property color accent: dark ? "#0a6fe0" : "#0069d9"
    readonly property color negative: "#c5221f"
    readonly property color negativeText: dark ? "#ffb4ad" : "#a31512"
    readonly property color positive: dark ? "#32d74b" : "#1f9d3a"

    // The parts of a chart, always in this order. Checked for color blindness and contrast in both modes.
    readonly property list<color> series: dark ? ["#338ced", "#e76624", "#00a888"] : ["#257de0", "#f47230", "#00b894"]

    readonly property color glass: dark ? Qt.rgba(0.08, 0.08, 0.12, 0.42) : Qt.rgba(1, 1, 1, 0.42)
    readonly property color control: dark ? Qt.rgba(1, 1, 1, 0.13) : Qt.rgba(1, 1, 1, 0.6)
    readonly property color controlHovered: dark ? Qt.rgba(1, 1, 1, 0.2) : Qt.rgba(1, 1, 1, 0.85)
    readonly property color track: dark ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(0, 0, 0, 0.1)
    readonly property color rim: dark ? Qt.rgba(1, 1, 1, 0.2) : Qt.rgba(1, 1, 1, 0.95)
    readonly property color outline: dark ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0, 0, 0, 0.08)
    readonly property color popup: dark ? "#2b2b33" : "#e6e8f0"
    // Dialogs lie over text, so their glass is less clear than that of the panels.
    readonly property color dialog: dark ? Qt.rgba(0.13, 0.13, 0.17, 0.7) : Qt.rgba(0.95, 0.96, 0.98, 0.68)
    readonly property color menu: dark ? Qt.rgba(0.13, 0.13, 0.17, 0.62) : Qt.rgba(0.96, 0.97, 0.99, 0.6)
    readonly property real shine: dark ? 0.38 : 0.6
    // The light at the pointer. White on white glass would hide the shapes behind it.
    readonly property real glow: dark ? 1 : 0.5
    readonly property real shadow: dark ? 0.45 : 0.2

    readonly property color base: dark ? "#10111c" : "#dfe6f5"
    readonly property color firstOrb: dark ? "#2b3fae" : "#8fb8ff"
    readonly property color secondOrb: dark ? "#7a2f8f" : "#f3b0dc"
    readonly property color thirdOrb: dark ? "#0f6f86" : "#9be5e0"
}
