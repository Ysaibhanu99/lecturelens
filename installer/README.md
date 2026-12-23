# Installer artwork

Page Turn artwork for the Windows installer. Source files come from the
[Page Turn logo kit](../docs/LectureLens-Page-Turn.zip).

| File | Size | Use |
| --- | --- | --- |
| `wizard-image.bmp` | 164 × 314, 24-bit | Inno Setup `WizardImageFile` (Midnight `#0D1728` background, stacked white mark) |
| `wizard-small-image.bmp` | 55 × 58, 24-bit | Inno Setup `WizardSmallImageFile` (symbol) |
| `setup-icon.ico` | multi-size | Inno Setup `SetupIconFile` and installer shortcuts |

The wizard bitmaps were composed with Pillow from the tracked Page Turn kit:
Midnight background `#0D1728`, soft white artwork `#EEF3FC`.

The Inno Setup script is part of the Windows executable and installer work in
`intelligent.md` (Day 18). Keep the BMP dimensions and 24-bit format when
replacing these files.
