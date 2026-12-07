# Presentation renders (optional, `3d` module)

Read this when the owner needs to sell the design: a homeowner deciding whether to buy a designer's service, a client approving finishes, a neighbor meeting. The sheets' 3D views (`3d-views.md`) are plain on purpose, because a plan checker wants flat colour and clean lines. A buyer wants real light, real materials, furniture and a garden. This page gives them two things from the same model:

1. **The presentation model**: one web page, `presentation.html`, that draws `model3d` with textures, sun and sky, soft shadows, furniture and planting. The owner can orbit it, walk through it, switch the light, and save stills.
2. **A finished image**: CrossBeam's `crossbeam_presentation_render` tool turns a still (or a screenshot of any 3D model) into a photoreal image, a dusk shot, or a watercolor sketch.

Both are concept images, never drawings. They help the owner sell and decide. They are not sources for any value on a sheet.

## 1. Build the presentation model

It needs the `3d` module (`00-connect.md` section 3) and a `model3d` block in project.json (`3d-views.md` section 2). Geometry is never typed again: a wall that moves in project.json moves in the presentation too.

```
python3 -m permitkit present project.json                       # build/presentation/presentation.html
python3 -m permitkit present project.json --still yard --time golden
python3 -m permitkit present project.json --still living --still orbit --time dusk --size 2400x1600
python3 -m permitkit present project.json --still yard --clay   # plain white massing
```

- `--still <camera>` saves a PNG from a camera id: one from `model3d.cameras`, one from `presentation.json` `cameras`, or `orbit` for the default view. Repeat it for more.
- `--time` is `day`, `golden`, `dusk` or `night`. Dusk and night light the rooms and the windows.
- Stills need Playwright or a Chrome or Chromium binary. Without one, open `presentation.html` and click **Save still**.
- The page loads three.js from a public CDN, so the browser needs the internet the first time.
- Open the page and look before you show anyone. Fix the model in project.json, never in the page.

## 2. presentation.json: the look

An optional file beside project.json. It holds the look only: finishes, furniture, planting, time of day. The kit never reads it for a sheet, so a sofa placed for a picture can never reach a drawing.

```json
{
  "title": "Garden ADU",
  "time": "golden",
  "materials": {
    "siding": { "finish": "board_batten", "rgb": "#e9e4da" },
    "roof": { "finish": "standing_seam", "rgb": "#3b3f44" },
    "wood_floor": { "finish": "oak_plank" }
  },
  "props": [
    { "type": "sofa", "x": 60, "y": 150, "faces": "S" },
    { "type": "dining_set", "x": 150, "y": 90 },
    { "type": "tree", "x": -120, "y": 260, "h": 216 },
    { "type": "patio_set", "x": 120, "y": -60 }
  ],
  "site": {
    "ground": "lawn",
    "pads": [{ "x0": 0, "y0": -96, "x1": 240, "y1": 0, "finish": "pavers" }]
  },
  "cameras": [
    { "id": "garden", "eye": [-180, -300, 64], "target": [120, 144, 72], "lens": 28 }
  ]
}
```

- Units are inches in the project's axes: x east, y north, z up (the same as `model3d`).
- `materials` names the materials `model3d` already uses. `finish` is one of the kit's finishes; `python3 -m permitkit present` lists them when one is wrong. `rgb` sets the colour.
- `props` are furniture and site objects: `type`, `x`, `y`, and optional `z`, `w`, `d`, `h`, `rot` (degrees) and `faces` (`N`, `E`, `S`, `W`). An unknown type is an error that lists the known ones.
- `site.pads` are paved or planted rectangles on the ground.
- Every value the file holds is a choice for a picture. Ask the owner for finishes and colours (`asking-the-owner.md`); do not invent a finish schedule from a render.

## 3. A finished image with crossbeam_presentation_render

1. Save a still (section 1), or take a screenshot of the owner's own 3D model. Pick the view that sells: the garden side, the main room from its doorway.
2. Upload it with `crossbeam_attach_images` (one HTTP PUT per file). Upload references too, if the owner has them: a siding sample, a fixture, a photo of a mood they like.
3. Call `crossbeam_presentation_render` with:
   - `view`: the still's attachment_id;
   - `style`: `photoreal-exterior`, `photoreal-interior`, `dusk-hero` or `hand-drawn`;
   - `subject`: one sentence on what the image shows ("the garden ADU from the lawn, late afternoon");
   - `notes`: the owner's art direction (finishes, planting, furniture, mood). Never a change to the design;
   - `references`: each `{attachment_id, label}`, with the label saying what to take from it;
   - `quality`: `standard`, or `high` for the final image the owner asked to be the best (slower, costs more);
   - `size`: `2K` by default; `4K` for print.
4. It takes 30 to 90 seconds and returns a link to the image (it works for 7 days) and a preview. Download the image into the project folder and show it.

The view fixes the camera and the design: the massing, the roof, every window and door. The image changes finishes, light, planting and mood only. If the result moved a window or added a story, render again; never draw from the image.

Each render uses CrossBeam AI allowance (no review credits). A clay still with good art direction often renders better than a busy textured one, because the engine has fewer colours to keep.

## 4. On a sheet

A render or a still on a sheet is a `kind: "concept"` image (`images-and-finishes.md`). The kit prints "CONCEPT RENDERING — NOT A CONSTRUCTION DOCUMENT" across it and QA fails a concept image without it. A permit set rarely needs one; a design review board or a neighbor packet may.

## 5. Privacy

The presentation page and the images can show the street, the neighbors and the address. Keep them in the owner's project folder. Do not post them, and do not put the address, the owner's name or a client's name in an image's `subject` or `notes`: the image needs none of them.
