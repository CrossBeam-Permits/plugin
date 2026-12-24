# The engineer packet

Read this when a part of the work needs a licensed engineer (stage 2 section 2 says so, a structural check reads ENGINEER REQUIRED, or a connection carries a load) and the owner or builder is ready to hire one, or asks "what do I send the engineer?" Builders who draw their own sets still pay an engineer to calculate and stamp the structure. A clear request makes that faster and cheaper: exactly what to design, and everything the engineer needs to design it, in one folder.

The packet is a request, never a design. It prints no member as adequate and no load the project has not recorded with its source. The engineer decides and stamps (non-negotiable 11).

## 1. Record what the engineer designs

Write each item in `engineering.items` in `project.json` as it comes up:

```json
"engineering": {
  "engineer": {"name": "...", "firm": "...", "license": "..."},
  "items": [
    {"id": "ENG-1", "what": "HEADER AT THE (E) GARAGE DOOR OPENING, IF THE WALL IS BEARING",
     "why": "Stage 2: a beam past the prescriptive tables needs an engineer (CD-004)",
     "sheets": ["A-3", "A-5"], "values": ["gd_w", "roof_pitch"], "status": "open"}
  ],
  "loads": [{"what": "ROOF LIVE LOAD", "text": "20 PSF", "cd": "CD-009"}],
  "questions": ["Can the (E) slab stay as the floor of the dwelling unit?"]
}
```

- `what` names the element and where it is, in words the engineer can find on a sheet.
- `why` cites the reason: the stage 2 answer, the code decision, or the table the member is past.
- `values` are the value keys the engineer needs (spans, heights, sizes); the packet prints each with its status and FV tags.
- `loads` are design loads you recorded with a code decision. Without one, leave the load to the engineer.
- `questions` are what you need the engineer to decide that is not a member: slab adequacy, a foundation in a hazard zone, whether a prescriptive path exists for an existing wall.

The kit adds the rest itself: with the structural module, every member past the tables, sized only by the kit's preliminary calc, or marked `design: "engineer"` and not yet stamped, and every failing table check (`structural.md`); and every `connections` entry whose basis is still `open`.

## 2. Build it

Build the set first, so the sheets go with it. Then:

```
python3 -m permitkit engineer project.json                       # read it
python3 -m permitkit engineer project.json --out build/engineer  # packet.md + the sheet PDFs
```

The folder holds `packet.md`, the built sheet PDFs, the photos (`photos/`), and `struct-calcs.md` (the kit's preliminary calc package) when the project has a structure block. The packet lists:

1. What to design and stamp, with why, the sheets and the values each item needs.
2. The scope and the project data.
3. The codes, the zoning and the site hazards (from the feasibility site file: liquefaction, fault, landslide, fire and flood zones, slope).
4. The design criteria and loads, each with its status or code decision.
5. The drawings and photos enclosed.
6. The values not yet verified in the field, ranked: the engineer should know what is still an estimate.
7. The questions for the engineer.
8. What comes back.

## 3. Send it, then record what comes back

- Sending it is an email outside the project: ask the owner first, naming the files and the recipient (non-negotiable 2). Most owners send it themselves.
- The photos in `photos/` are copies of the original files, so a phone photo there still holds the place and time it was taken. Tell the owner before it goes to anyone who should not have them.
- Set the items' `status` to `sent`.
- When the stamped design comes back: for a member, set its `design: "engineer"` block with `stamped: true` and the `calc_ref` (`structural.md`); for a connection, set `basis: "engineer"` and its `evidence`; for an item, set `status: "stamped"` and `calc_ref`. Draw the engineer's sizes and details from their calculation, add their sheets to `logs/sheet-index.md` as `by others (<engineer>)`, and rebuild.
- An engineer's change to the architecture (a wider wall, a post in a room) goes to the owner like any design change (`01-scope.md` section 6).
