import pygame
from OpenGL.GL import *

# Horizon colour used for the clear colour and distance fog so terrain melts into the sky.
HORIZON_COLOR = (0.80, 0.90, 0.97)


class Skybox:
    def __init__(self):
        self.textures = self.load_skybox_textures()

    def load_skybox_textures(self):
        texture_paths = [
            'assets/skybox/Daylight Box_Right.bmp', 'assets/skybox/Daylight Box_Left.bmp',
            'assets/skybox/Daylight Box_Top.bmp', 'assets/skybox/Daylight Box_Bottom.bmp',
            'assets/skybox/Daylight Box_Front.bmp', 'assets/skybox/Daylight Box_Back.bmp'
        ]
        textures = []
        for path in texture_paths:
            texture_surface = pygame.image.load(path)
            texture_data = pygame.image.tostring(texture_surface, "RGB", True)
            tex_id = glGenTextures(1)
            glBindTexture(GL_TEXTURE_2D, tex_id)
            glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, texture_surface.get_width(), texture_surface.get_height(), 0, GL_RGB, GL_UNSIGNED_BYTE, texture_data)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
            textures.append(tex_id)
        return textures

    def draw(self, player_pos):
        glPushMatrix()
        glTranslatef(player_pos[0], player_pos[1], player_pos[2])

        size = 100
        glDisable(GL_LIGHTING)
        glDisable(GL_FOG)
        glDepthMask(GL_FALSE)
        glColor3f(1.0, 1.0, 1.0)

        quads = [
            [self.textures[0], [size, -size, -size], [size, size, -size], [size, size, size], [size, -size, size]],
            [self.textures[1], [-size, -size, size], [-size, size, size], [-size, size, -size], [-size, -size, -size]],
            [self.textures[2], [-size, size, size], [size, size, size], [size, size, -size], [-size, size, -size]],
            [self.textures[3], [-size, -size, -size], [size, -size, -size], [size, -size, size], [-size, -size, size]],
            [self.textures[4], [-size, -size, size], [size, -size, size], [size, size, size], [-size, size, size]],
            [self.textures[5], [size, -size, -size], [-size, -size, -size], [-size, size, -size], [size, size, -size]]
        ]

        # The textures' lower half is a flat haze; drop it so the clear colour (== fog colour) shows instead
        glClipPlane(GL_CLIP_PLANE0, (0.0, 1.0, 0.0, 2.0))
        glEnable(GL_CLIP_PLANE0)
        glEnable(GL_TEXTURE_2D)
        for tex_id, v1, v2, v3, v4 in quads:
            glBindTexture(GL_TEXTURE_2D, tex_id)
            glBegin(GL_QUADS)
            glTexCoord2f(0, 0); glVertex3fv(v1)
            glTexCoord2f(1, 0); glVertex3fv(v2)
            glTexCoord2f(1, 1); glVertex3fv(v3)
            glTexCoord2f(0, 1); glVertex3fv(v4)
            glEnd()
        glDisable(GL_TEXTURE_2D)
        glDisable(GL_CLIP_PLANE0)

        glDepthMask(GL_TRUE)
        glEnable(GL_LIGHTING)
        glEnable(GL_FOG)
        glPopMatrix()
