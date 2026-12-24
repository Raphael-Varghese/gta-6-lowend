#version 120

// Stylised sunset lighting for vertex-coloured meshes:
// wrapped sun light, sky-tinted ambient, a soft specular, a rim glow, and
// distance fog that blends into the horizon colour. Works without textures,
// without normal maps, and without PBR.

uniform vec3 sun_dir;
uniform vec3 sun_color;
uniform vec3 ambient_color;
uniform vec3 rim_color;
uniform vec3 fog_color;
uniform vec3 camera_pos;
uniform float fog_near;
uniform float fog_far;
uniform float spec_strength;

varying vec4 v_color;
varying vec3 v_world_pos;
varying vec3 v_world_normal;

void main() {
    vec3 n = normalize(v_world_normal);
    vec3 l = normalize(sun_dir);
    vec3 v = normalize(camera_pos - v_world_pos);
    vec3 base = v_color.rgb;

    float ndl = dot(n, l);
    float wrap = clamp((ndl + 0.25) / 1.25, 0.0, 1.0);
    float sky = 0.5 + 0.5 * n.z;
    vec3 ambient = ambient_color * mix(0.62, 1.12, sky);
    vec3 lit = base * (ambient + sun_color * wrap);

    vec3 half_dir = normalize(l + v);
    float spec = pow(max(dot(n, half_dir), 0.0), 42.0);
    lit += sun_color * (spec * spec_strength);

    float rim = pow(1.0 - max(dot(n, v), 0.0), 3.0);
    lit += rim_color * rim * 0.30 * (0.35 + 0.65 * base);

    float dist = distance(camera_pos, v_world_pos);
    float fog = smoothstep(fog_near, fog_far, dist);
    vec3 color = mix(lit, fog_color, fog);
    gl_FragColor = vec4(clamp(color, 0.0, 1.0), v_color.a);
}
