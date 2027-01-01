// ABOUTME: Draws a list that passes under the bars of its panel: near its ends the rows blur and fade away.
// ABOUTME: Compile it with `make shaders` after each change. Qt loads the compiled edge.frag.qsb.
#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float upper; // height of the zone at the top
    float lower; // height of the zone at the bottom
    vec2 size;   // of the list
};
layout(binding = 1) uniform sampler2D source;

const float REACH = 12.0;
const int TAPS = 20;
// The samples come from a smaller copy of the list. Without it the letters show as ghosts.
const float SMALLER = 2.0;

void main() {
    float y = qt_TexCoord0.y * size.y;
    // 0 at the inner edge of a bar, and 1 at the end of the list.
    float depth = clamp(max(1.0 - y / max(upper, 1.0), 1.0 - (size.y - y) / max(lower, 1.0)), 0.0, 1.0);
    if (depth <= 0.0) {
        fragColor = texture(source, qt_TexCoord0) * qt_Opacity;
        return;
    }
    float reach = REACH * smoothstep(0.0, 0.45, depth);
    vec4 sum = vec4(0.0);
    for (int i = 0; i < TAPS; i++) {
        float angle = float(i) * 2.39996;
        float away = reach * sqrt((float(i) + 0.5) / float(TAPS));
        sum += texture(source, qt_TexCoord0 + away * vec2(cos(angle), sin(angle)) / size, SMALLER * smoothstep(0.0, 0.2, depth));
    }
    // Most of the row is gone where the controls of the bar are, so their text stays readable.
    float strength = 1.0 - 0.65 * smoothstep(0.0, 0.22, depth) - 0.35 * smoothstep(0.5, 1.0, depth);
    fragColor = sum / float(TAPS) * strength * qt_Opacity;
}
