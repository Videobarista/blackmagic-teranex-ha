# Brand

`icon.png` (256x256) and `icon@2x.png` (512x512) are an original, generic
design made for this project: a small 4:3 picture becoming a wide 16:9
picture. It is not the Blackmagic Design logo.

The copies Home Assistant actually reads live in
`custom_components/blackmagic_teranex/brand/`. Home Assistant 2026.3 and
later reads brand images from that folder, taking priority over the brands
CDN; nothing needs to be configured. That folder holds only the images
themselves, because Home Assistant's own check accepts nothing else there.
This folder holds the same files as source material for anyone forking the
project.

To use different artwork, replace the files in
`custom_components/blackmagic_teranex/brand/` with your own PNGs of the same
names and sizes and restart Home Assistant. Other names Home Assistant
supports there are `dark_icon.png`, `logo.png`, `dark_logo.png` and their
`@2x` variants. The Blackmagic Design and Teranex names and marks belong to
Blackmagic Design.
