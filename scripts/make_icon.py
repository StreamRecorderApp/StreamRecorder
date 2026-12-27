"""Genera assets/app.ico (icono del .exe y de la bandeja). Ejecutar: python scripts/make_icon.py"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 1024  # se dibuja grande y se reduce para que quede nítido
OUT = Path(__file__).resolve().parent.parent / "assets"


def draw_icon() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Fondo: cuadrado redondeado con degradado azul oscuro
    bg = Image.new("RGBA", (S, S))
    top, bottom = (38, 48, 70), (14, 17, 24)
    for y in range(S):
        t = y / (S - 1)
        c = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)) + (255,)
        ImageDraw.Draw(bg).line([(0, y), (S, y)], fill=c)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((40, 40, S - 40, S - 40), radius=210, fill=255)
    img.paste(bg, (0, 0), mask)

    # Borde sutil
    ImageDraw.Draw(img).rounded_rectangle((40, 40, S - 40, S - 40), radius=210, outline=(90, 104, 132, 255), width=14)

    # Resplandor rojo detrás del punto
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((262, 262, S - 262, S - 262), fill=(229, 62, 62, 170))
    glow = glow.filter(ImageFilter.GaussianBlur(70))
    img = Image.alpha_composite(img, glow)

    d = ImageDraw.Draw(img)
    # Anillo blanco (objetivo de cámara) y punto rojo de "grabando"
    d.ellipse((222, 222, S - 222, S - 222), outline=(235, 240, 248, 255), width=46)
    d.ellipse((330, 330, S - 330, S - 330), fill=(229, 52, 52, 255))
    # Brillo en el punto
    d.ellipse((400, 392, 480, 472), fill=(255, 170, 170, 200))
    return img


def main() -> None:
    OUT.mkdir(exist_ok=True)
    big = draw_icon()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "app.png")
    big.save(OUT / "app.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Icono generado en", OUT)


if __name__ == "__main__":
    main()
