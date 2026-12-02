// Neon Stickman Melee v9 — WebGL2 Post-Processing Fragment Shader
// Selective Neon Bloom + Subtle Chromatic Edge + Cyber Vignette
precision highp float;

uniform sampler2D u_scene;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_bloomStrength;
uniform float u_chromatic;

varying vec2 v_uv;

vec3 sampleGlow(vec2 uv, vec2 texel) {
    vec3 acc = vec3(0.0);
    float weights[5];
    weights[0] = 0.227027;
    weights[1] = 0.1945946;
    weights[2] = 0.1216216;
    weights[3] = 0.054054;
    weights[4] = 0.016216;

    // 2D cross + diagonal separable approximation for crisp neon halo
    for (int i = 1; i < 5; i++) {
        float off = float(i) * 2.4;
        vec3 s1 = texture2D(u_scene, uv + vec2(texel.x * off, 0.0)).rgb;
        vec3 s2 = texture2D(u_scene, uv - vec2(texel.x * off, 0.0)).rgb;
        vec3 s3 = texture2D(u_scene, uv + vec2(0.0, texel.y * off)).rgb;
        vec3 s4 = texture2D(u_scene, uv - vec2(0.0, texel.y * off)).rgb;
        vec3 avg = (s1 + s2 + s3 + s4) * 0.25;
        float lum = dot(avg, vec3(0.2126, 0.7152, 0.0722));
        acc += avg * smoothstep(0.32, 0.95, lum) * weights[i];
    }
    return acc;
}

void main() {
    vec2 texel = 1.0 / u_resolution;
    vec2 centered = v_uv - 0.5;
    float dist = length(centered);

    // Subtle radial chromatic aberration at screen edges
    vec2 ca = centered * dist * u_chromatic;
    float r = texture2D(u_scene, v_uv + ca).r;
    float g = texture2D(u_scene, v_uv).g;
    float b = texture2D(u_scene, v_uv - ca).b;
    vec3 base = vec3(r, g, b);

    // Selective additive neon bloom
    vec3 bloom = sampleGlow(v_uv, texel) * u_bloomStrength;
    vec3 col = base + bloom;

    // Subtle cyber scanline & atmospheric vignette
    float scan = 0.985 + 0.015 * sin(v_uv.y * u_resolution.y * 1.5 + u_time * 3.0);
    float vig = 1.0 - smoothstep(0.55, 1.15, dist * 1.35);
    col *= scan * mix(0.76, 1.0, vig);

    // Filmic tone-mapping to preserve razor-sharp white-hot weapon cores
    col = col / (col + vec3(0.18));
    gl_FragColor = vec4(col, 1.0);
}
