// ABOUTME: Draws one pane of glass: it bends and blurs the backdrop, and adds a tint, a bright rim and a shadow.
// ABOUTME: Compile it with `make shaders` after each change. Qt loads the compiled glass.frag.qsb.
#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float radius;
    float margin;   // space around the pane, for the shadow
    float shadow;
    vec2 size;      // of this item, with the margin
    vec2 origin;    // of this item in the backdrop
    vec2 sceneSize; // of the backdrop
    vec4 tint;
    float shine;
    float glow;     // strength of the light at the pointer
    vec2 light;     // the pointer, in the backdrop
    float blur;     // reach of the blur in pixels
};
layout(binding = 1) uniform sampler2D backdrop;

const float BEZEL = 24.0;
const int TAPS = 24;
const float VIBRANCY = 1.5;

float roundedBox(vec2 point, vec2 halfSize, float r) {
    vec2 q = abs(point) - halfSize + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

vec3 blurred(vec2 position) {
    vec3 sum = vec3(0.0);
    for (int i = 0; i < TAPS; i++) {
        float angle = float(i) * 2.39996;
        float reach = blur * sqrt((float(i) + 0.5) / float(TAPS));
        sum += texture(backdrop, (position + reach * vec2(cos(angle), sin(angle))) / sceneSize).rgb;
    }
    return sum / float(TAPS);
}

void main() {
    vec2 halfSize = size * 0.5 - margin;
    vec2 point = (qt_TexCoord0 - 0.5) * size;
    float r = min(radius, min(halfSize.x, halfSize.y));
    float distance = roundedBox(point, halfSize, r);
    float inside = 1.0 - smoothstep(-0.7, 0.7, distance);

    vec2 e = vec2(0.5, 0.0);
    vec2 normal = vec2(roundedBox(point + e.xy, halfSize, r) - roundedBox(point - e.xy, halfSize, r),
                       roundedBox(point + e.yx, halfSize, r) - roundedBox(point - e.yx, halfSize, r));
    normal /= max(length(normal), 0.001);

    // The edge of the pane is a lens: it shows the backdrop from farther inside, and splits its colors a little.
    float edge = clamp(1.0 + distance / BEZEL, 0.0, 1.0);
    vec2 bend = -normal * edge * edge * edge * BEZEL * 3.6;
    vec2 position = origin + qt_TexCoord0 * size;
    vec3 color = vec3(blurred(position + bend * 0.8).r, blurred(position + bend).g, blurred(position + bend * 1.2).b);

    // The tint makes colors dull, so the glass first makes the colors behind it stronger.
    color = max(mix(vec3(dot(color, vec3(0.2126, 0.7152, 0.0722))), color, VIBRANCY), 0.0);

    // Qt passes colors with their alpha already multiplied in.
    color = color * (1.0 - tint.a) + tint.rgb;

    float rim = smoothstep(-1.8, -0.6, distance);
    float facing = pow(abs(dot(normal, normalize(vec2(-0.6, -1.0)))), 1.5);
    color += shine * (rim * (0.2 + 0.8 * facing) + 0.05 * edge * edge * edge);

    // The pointer is a soft light. The rim near it is brighter than the face of the glass.
    float away = length(position - light) / 190.0;
    color += glow * exp(-away * away) * (0.10 + 0.45 * rim);

    float below = roundedBox(point - vec2(0.0, margin * 0.25), halfSize, r);
    float shade = shadow * (1.0 - smoothstep(-margin * 0.6, margin * 0.75, below));
    fragColor = vec4(min(color, 1.0) * inside, inside + shade * (1.0 - inside)) * qt_Opacity;
}
