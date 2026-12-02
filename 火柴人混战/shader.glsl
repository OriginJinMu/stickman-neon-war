// shader.glsl - Neon Stickman Duel v11 Post-Processing Fragment Shader
// Compatible with WebGL2 (#version 300 es) and desktop GLSL (#version 330 core)
#ifdef GL_ES
precision highp float;
#endif

in vec2 v_uv;
out vec4 fragColor;

uniform sampler2D u_scene;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_hitstop;      // 0.0..1.0 during impact freeze
uniform float u_chromatic;    // chromatic aberration intensity
uniform float u_lightning;    // global electric flash 0.0..1.0
uniform float u_bloomStrength;

// 9-tap separable-style radial bloom kernel (no muddy purple tint)
vec3 sampleBloom(vec2 uv, vec2 texel) {
    vec3 sum = vec3(0.0);
    float weights[5] = float[](0.227027, 0.1945946, 0.1216216, 0.054054, 0.016216);
    vec2 dirs[4] = vec2[](
        vec2(1.0, 0.0), vec2(0.0, 1.0),
        vec2(0.707, 0.707), vec2(-0.707, 0.707)
    );
    for (int d = 0; d < 4; d++) {
        for (int i = 1; i < 5; i++) {
            vec2 off = dirs[d] * float(i) * texel * 2.5;
            vec3 c1 = texture(u_scene, clamp(uv + off, 0.0, 1.0)).rgb;
            vec3 c2 = texture(u_scene, clamp(uv - off, 0.0, 1.0)).rgb;
            // Threshold bright neon strokes only
            float l1 = dot(c1, vec3(0.299, 0.587, 0.114));
            float l2 = dot(c2, vec3(0.299, 0.587, 0.114));
            sum += max(c1 - 0.35, 0.0) * weights[i] * step(0.25, l1);
            sum += max(c2 - 0.35, 0.0) * weights[i] * step(0.25, l2);
        }
    }
    return sum * 0.35;
}

void main() {
    vec2 texel = 1.0 / max(u_resolution, vec2(1.0));
    vec2 centered = v_uv - 0.5;
    float dist = length(centered);

    // Directional chromatic aberration on parry / execution hitstop
    float ca = (u_chromatic + u_hitstop * 0.85) * 0.0045 * dist;
    vec2 dir = dist > 0.0001 ? normalize(centered) : vec2(0.0);

    float r = texture(u_scene, clamp(v_uv + dir * ca, 0.0, 1.0)).r;
    float g = texture(u_scene, v_uv).g;
    float b = texture(u_scene, clamp(v_uv - dir * ca, 0.0, 1.0)).b;
    vec3 color = vec3(r, g, b);

    // Crisp neon bloom
    vec3 bloom = sampleBloom(v_uv, texel);
    color += bloom * u_bloomStrength;

    // Electric overcharge subtle cyan-white flash on execution
    color += vec3(0.18, 0.75, 1.0) * u_lightning * 0.18;

    // Subtle cyber scanline & clean steel-navy vignette (zero purple cast)
    float scan = 0.985 + 0.015 * sin(v_uv.y * u_resolution.y * 1.5);
    float vig = smoothstep(0.95, 0.35, dist);
    color *= scan * mix(0.72, 1.0, vig);

    // Filmic ACES-like soft highlight roll-off
    color = color / (color + vec3(0.85)) * 1.35;

    fragColor = vec4(clamp(color, 0.0, 1.0), 1.0);
}
