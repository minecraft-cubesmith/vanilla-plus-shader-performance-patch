"""Off-screen OpenGL compatibility context through EGL. Needs PyOpenGL and Mesa."""

import ctypes
import os

os.environ.setdefault("PYOPENGL_PLATFORM", "egl")

from OpenGL import EGL, GL  # noqa: E402
from OpenGL.EGL.EXT.platform_base import eglGetPlatformDisplayEXT  # noqa: E402

_PLATFORM_SURFACELESS_MESA: int = 0x31DD
_CONTEXT_MAJOR: int = 0x3098
_CONTEXT_MINOR: int = 0x30FB
_CONTEXT_PROFILE_MASK: int = 0x30FD
_CORE_PROFILE: int = 1
_COMPATIBILITY_PROFILE: int = 2


def create_context(core: bool = False) -> str:
    """Create an OpenGL 4.5 context and make it current.

    Args:
        core: Whether to use the core profile and not the compatibility profile.

    Returns:
        Description of the driver.

    Raises:
        RuntimeError: If the driver does not offer such a context.
    """
    display: object = eglGetPlatformDisplayEXT(_PLATFORM_SURFACELESS_MESA, None, None)
    major, minor = ctypes.c_long(), ctypes.c_long()
    EGL.eglInitialize(display, major, minor)
    EGL.eglBindAPI(EGL.EGL_OPENGL_API)

    configs: ctypes.Array[EGL.EGLConfig] = (EGL.EGLConfig * 1)()
    count: ctypes.c_long = ctypes.c_long()
    wanted: ctypes.Array[EGL.EGLint] = (EGL.EGLint * 3)(
        EGL.EGL_RENDERABLE_TYPE, EGL.EGL_OPENGL_BIT, EGL.EGL_NONE
    )
    EGL.eglChooseConfig(display, wanted, configs, 1, count)

    attributes: ctypes.Array[EGL.EGLint] = (EGL.EGLint * 7)(
        _CONTEXT_MAJOR,
        4,
        _CONTEXT_MINOR,
        5,
        _CONTEXT_PROFILE_MASK,
        _CORE_PROFILE if core else _COMPATIBILITY_PROFILE,
        EGL.EGL_NONE,
    )
    context: object = EGL.eglCreateContext(
        display, configs[0], EGL.EGL_NO_CONTEXT, attributes
    )
    if not EGL.eglMakeCurrent(display, EGL.EGL_NO_SURFACE, EGL.EGL_NO_SURFACE, context):
        raise RuntimeError("Cannot create an OpenGL 4.5 context")
    return GL.glGetString(GL.GL_VERSION).decode()


def build_program(vertex: str, fragment: str) -> tuple[int, str]:
    """Compile and link a program.

    Args:
        vertex: Vertex shader source.
        fragment: Fragment shader source.

    Returns:
        The program name, or 0 with the compiler or linker log.
    """
    program: int = GL.glCreateProgram()
    for kind, source in (
        (GL.GL_VERTEX_SHADER, vertex),
        (GL.GL_FRAGMENT_SHADER, fragment),
    ):
        shader: int = GL.glCreateShader(kind)
        GL.glShaderSource(shader, source)
        GL.glCompileShader(shader)
        if not GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS):
            stage: str = "vertex" if kind == GL.GL_VERTEX_SHADER else "fragment"
            return 0, f"{stage}: {GL.glGetShaderInfoLog(shader).decode()}"
        GL.glAttachShader(program, shader)
        GL.glDeleteShader(shader)
    GL.glLinkProgram(program)
    if not GL.glGetProgramiv(program, GL.GL_LINK_STATUS):
        return 0, f"link: {GL.glGetProgramInfoLog(program).decode()}"
    return program, ""
