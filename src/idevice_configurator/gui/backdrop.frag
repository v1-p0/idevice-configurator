// ABOUTME: Draws the soft colored shapes behind the glass. They give the glass something to bend.
// ABOUTME: Compile it with `make shaders` after each change. Qt loads the compiled backdrop.frag.qsb.
#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 size;
    vec4 base;
    vec4 first;
    vec4 second;
    vec4 third;
    float phase;    // moves the shapes. Each page has its own number.
};

float orb(vec2 center, float reach) {
    // Each shape goes its own way, because its place is a part of the angle.
    vec2 angle = vec2(phase * 1.1 + center.y * 5.0, phase * 0.8 + center.x * 7.0);
    vec2 place = center + 0.07 * (sin(angle) - sin(vec2(center.y * 5.0, center.x * 7.0)));
    vec2 point = qt_TexCoord0 * size - place * size;
    return 1.0 - smoothstep(reach * 0.78, reach, length(point));
}

void main() {
    float unit = max(size.x, size.y);
    vec3 color = base.rgb;
    color = mix(color, first.rgb, 0.85 * orb(vec2(0.12, 0.10), unit * 0.42));
    color = mix(color, second.rgb, 0.80 * orb(vec2(0.95, 0.30), unit * 0.40));
    color = mix(color, third.rgb, 0.75 * orb(vec2(0.38, 1.02), unit * 0.46));
    color = mix(color, first.rgb, 0.90 * orb(vec2(0.74, 0.86), unit * 0.17));
    color = mix(color, third.rgb, 0.70 * orb(vec2(0.62, 0.12), unit * 0.11));
    fragColor = vec4(color, 1.0) * qt_Opacity;
}
