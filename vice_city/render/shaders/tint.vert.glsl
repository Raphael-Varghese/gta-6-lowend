#version 120

// Vertex-color scene shader used by GTA 6 Low-End on OpenGL 2.1 and newer.
// No textures and no PBR inputs are needed: base colour comes from the mesh
// vertex colours, and lighting is done per pixel in the fragment shader.

uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelMatrix;

attribute vec4 p3d_Vertex;
attribute vec3 p3d_Normal;
attribute vec4 p3d_Color;

uniform vec4 p3d_ColorScale;

varying vec4 v_color;
varying vec3 v_world_pos;
varying vec3 v_world_normal;

void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    vec4 world = p3d_ModelMatrix * p3d_Vertex;
    v_world_pos = world.xyz;
    v_world_normal = (p3d_ModelMatrix * vec4(p3d_Normal, 0.0)).xyz;
    v_color = p3d_Color * p3d_ColorScale;
}
