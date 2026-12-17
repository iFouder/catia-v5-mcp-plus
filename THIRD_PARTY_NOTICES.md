# Third-party notices

CATIA V5 MCP Plus is a derivative project. The following notices are provided
under the MIT License.

## catia-v5-mcp-server (upstream)

This project includes code derived from
[daiemon12/catia-v5-mcp-server](https://github.com/daiemon12/catia-v5-mcp-server).

```
MIT License

Copyright (c) 2026 Adam M'HAMDI
Copyright (c) 2026 Ondřej Schiller
Copyright (c) 2026 Chong Zhu

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## AstroQuestStudio/catia-v5-mcp (design reference)

The batch orchestration design (pre-execution validation, dry-run, per-step
reports) and the visibility mechanism (selection + `VisProperties.SetShow`)
were informed by
[AstroQuestStudio/catia-v5-mcp](https://github.com/AstroQuestStudio/catia-v5-mcp).
No substantial code was copied; the implementations in this repository are
original. That project is MIT-licensed:

```
MIT License

Copyright (c) 2026 daiemon12
Copyright (c) 2026 AstroQuest Studio

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## catia_terminal_node / catia_activate_node (contributed tools)

`catia_mcp/tools/activate_node.py` is the v2 `catia_terminal_node` package by
h0057 (MIT). It provides `catia_activate_node` and
`catia_deactivate_node`, recursively calling
`Product.ActivateDefaultShape()` / `Product.DesactivateDefaultShape()` and
reading back `GetActiveShapeName()`; the commands are idempotent. See the
package README for usage and the interactive-session/gen_py caveats.

```
MIT License

Copyright (c) 2026 h0057

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Additions

The Plus build's additions (hide/show tools, batch implementation, packaging,
tests) are © 2026 iFouder and distributed under the MIT License; see [LICENSE](LICENSE).
