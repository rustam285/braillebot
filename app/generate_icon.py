"""
Генератор иконки для BrailleBot
Создает простую иконку с символом Брайля
"""

from PIL import Image, ImageDraw, ImageFont
import os

# Создаем изображение 256x256
size = 256
img = Image.new('RGB', (size, size), color='#2C3E50')  # Темно-синий фон
draw = ImageDraw.Draw(img)

# Рисуем 6 точек Брайля (символ полной ячейки)
dot_radius = 20
margin = 60
spacing_x = 50
spacing_y = 60

# Позиции точек (2 колонки, 3 ряда)
dots = [
    (margin + spacing_x * 0, margin + spacing_y * 0),  # Точка 1
    (margin + spacing_x * 0, margin + spacing_y * 1),  # Точка 2
    (margin + spacing_x * 0, margin + spacing_y * 2),  # Точка 3
    (margin + spacing_x * 1, margin + spacing_y * 0),  # Точка 4
    (margin + spacing_x * 1, margin + spacing_y * 1),  # Точка 5
    (margin + spacing_x * 1, margin + spacing_y * 2),  # Точка 6
]

# Рисуем белые точки
for x, y in dots:
    draw.ellipse(
        [x - dot_radius, y - dot_radius, x + dot_radius, y + dot_radius],
        fill='#ECF0F1',  # Белый цвет
        outline='#BDC3C7',  # Серая обводка
        width=2
    )

# Сохраняем в разных размерах для .ico
icon_sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
icons = []

for icon_size in icon_sizes:
    resized = img.resize(icon_size, Image.Resampling.LANCZOS)
    icons.append(resized)

# Сохраняем как .ico
output_path = 'icon.ico'
icons[0].save(
    output_path,
    format='ICO',
    sizes=[(img.width, img.height) for img in icons],
    append_images=icons[1:]
)

print(f"✅ Иконка создана: {output_path}")
print(f"📏 Размеры: {', '.join([f'{s[0]}x{s[1]}' for s in icon_sizes])}")
