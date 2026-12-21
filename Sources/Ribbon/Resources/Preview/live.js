"use strict";

(() => {
    const {
        Annotation, Compartment, Decoration, EditorSelection, EditorState, EditorView, StateField, WidgetType,
        closeSearchPanel, defaultKeymap, findNext, findPrevious, keymap, openSearchPanel, search,
        classHighlighter, findClusterBreak, history, indentUnit, indentWithTab, lineNumbers, pythonLanguage,
        redo, syntaxHighlighting, undo, Vim, vim
    } = RibbonEditor;
    const markdown = window.ribbonMath.createMarkdown();
    const fromApp = Annotation.define();
    const codeFont = new Compartment();
    const markdownStyle = new Compartment();
    const vimMode = new Compartment();
    const vimBindings = vim({ status: true });
    let view;
    let codeEditor = false;
    let generation = 0;
    let waiting = false;
    let lastKey;
    const linux = window.ribbonLinux === true;

    function send(message) {
        if (linux) return Promise.resolve(window.webkit.messageHandlers.ribbonLinux.postMessage(JSON.stringify(message)));
        return window.webkit.messageHandlers.ribbonLive.postMessage({ ...message, generation });
    }

    Vim.defineEx("write", "w", () => send({ kind: "save" }).catch(console.error));
    Vim.defineEx("undo", "u", () => command("undo"));
    Vim.defineEx("redo", "red", () => command("redo"));
    Vim.defineAction("undo", (_, args) => command("undo", args.repeat));
    Vim.defineAction("redo", (_, args) => command("redo", args.repeat));

    function parseBlocks(source, previous = new Map()) {
        const lineStarts = [0];
        for (let position = source.indexOf("\n"); position !== -1; position = source.indexOf("\n", position + 1)) {
            lineStarts.push(position + 1);
        }
        const environment = {};
        const blocks = markdown.parse(source, environment);
        const matches = [];
        const tables = [];
        const rendered = new Map();
        for (let index = 0; index < blocks.length; index++) {
            const block = blocks[index];
            if (!block.map) continue;
            const [start, end] = block.map;
            const from = lineStarts[start];
            const to = end < lineStarts.length ? lineStarts[end] - 1 : source.length;
            if (block.type === "table_open") {
                let close = index + 1;
                while (blocks[close].type !== "table_close") close++;
                const html = markdown.renderer.render(blocks.slice(index, close + 1), markdown.options, environment);
                tables.push({ from, to, widget: new TableWidget(html) });
                index = close;
            } else if (block.type === "math_display") {
                matches.push({ from, to, source: block.content, block: true, doubled: false, editOffset: from });
            } else if (block.type === "inline") {
                const tokens = [];
                markdown.inline.parse(source.slice(from, to), markdown, environment, tokens);
                for (const token of tokens) {
                    if (token.type !== "math_inline") continue;
                    const { from: start, to: end, doubled, openingLength } = token.meta;
                    matches.push({ from: from + start, to: from + end, source: token.content, doubled,
                                   block: false, editOffset: from + start + openingLength });
                }
            }
        }
        for (const equation of matches) {
            const id = (equation.block ? "block:" : equation.doubled ? "display-inline:" : "inline:") + equation.source;
            let result = rendered.get(id) ?? previous.get(id);
            if (!result) {
                try {
                    result = { html: window.ribbonMath.typeset(equation.source, equation.block, equation.doubled) };
                } catch (error) {
                    if (!(error instanceof window.katex.ParseError)) throw error;
                    result = { error: error.message };
                }
            }
            rendered.set(id, result);
            equation.render = result;
        }
        matches.sort((a, b) => a.from - b.from);
        return { matches, rendered, tables };
    }

    function decorate(document, state) {
        const ranges = window.ribbonMarkdown.decorations(document.formatting, state.selection);
        for (const { from, to, widget } of document.tables) {
            const editing = state.selection.ranges.some(range => range.empty
                ? from < range.head && range.head < to
                : from < range.to && range.from < to);
            if (!editing) {
                ranges.push(Decoration.replace({ widget, block: true, inclusive: false }).range(from, to));
            }
        }
        const { matches } = document;
        for (const equation of matches) {
            const { from, to, block, render } = equation;
            if (state.selection.ranges.some(range => range.empty
                ? range.head > from && range.head < to
                : range.from < to && range.to > from)) continue;
            if (render.html) {
                ranges.push(Decoration.replace({
                    widget: new EquationWidget(equation, render.html),
                    block, inclusive: false
                }).range(from, to));
            } else {
                ranges.push(Decoration.mark({
                    class: "live-equation-invalid", attributes: { title: render.error }
                }).range(from, to));
            }
        }
        return Decoration.set(ranges, true);
    }

    class TableWidget extends WidgetType {
        constructor(html) {
            super();
            this.html = html;
        }
        eq(other) { return this.html === other.html; }
        toDOM(editor) {
            const container = document.createElement("div");
            container.className = "live-table";
            container.innerHTML = this.html;
            const table = container.querySelector("table");
            container.title = "Click to edit the Markdown table";
            container.tabIndex = 0;
            container.setAttribute("aria-label", "Markdown table. Press Enter to edit.");
            const edit = (row = 0) => {
                const doc = editor.state.doc;
                const header = doc.lineAt(editor.posAtDOM(container));
                const line = doc.line(header.number + row + (row > 0 ? 1 : 0));
                editor.dispatch({ selection: { anchor: Math.min(line.from + 1, line.to) }, scrollIntoView: true });
                editor.focus();
            };
            container.addEventListener("mousedown", event => {
                if (event.button !== 0 || event.shiftKey) return;
                const row = event.target.closest("tr")
                    ?? Array.from(table.rows).find(row => event.clientY <= row.getBoundingClientRect().bottom)
                    ?? table.rows[table.rows.length - 1];
                event.preventDefault();
                edit(row.rowIndex);
            });
            container.addEventListener("keydown", event => {
                if (event.key !== "Enter" || event.target !== container) return;
                event.preventDefault();
                edit();
            });
            container.addEventListener("load", () => editor.requestMeasure(), true);
            return container;
        }
    }

    class EquationWidget extends WidgetType {
        constructor(equation, html) {
            super();
            this.equation = equation;
            this.html = html;
        }
        eq(other) {
            return this.equation.block === other.equation.block && this.html === other.html;
        }
        toDOM(editor) {
            const container = document.createElement(this.equation.block ? "div" : "span");
            container.className = this.equation.block ? "live-equation live-equation-block" : "live-equation";
            container.innerHTML = this.html;
            container.title = "Click to edit LaTeX";
            container.addEventListener("mousedown", event => {
                if (event.button !== 0 || event.shiftKey) return;
                event.preventDefault();
                const offset = editor.posAtDOM(container);
                const current = editor.state.field(renderingField).matches.find(equation => equation.from === offset);
                if (!current) return;
                const position = current.block ? Math.min(current.to - 1, current.from + 2) : current.editOffset;
                editor.dispatch({ selection: { anchor: position }, scrollIntoView: true });
                editor.focus();
            });
            return container;
        }
    }

    function parseDocument(state, previous) {
        const source = state.doc.toString();
        const blocks = parseBlocks(source, previous);
        return {
            ...blocks,
            formatting: window.ribbonMarkdown.formatting(state.doc, source, blocks.matches, blocks.tables)
        };
    }

    const renderingField = StateField.define({
        create(state) {
            const document = parseDocument(state);
            return { ...document, decorations: decorate(document, state) };
        },
        update(value, transaction) {
            if (!transaction.docChanged && !transaction.selection) return value;
            const document = transaction.docChanged
                ? parseDocument(transaction.state, value.rendered) : value;
            return { ...document, decorations: decorate(document, transaction.state) };
        },
        provide: field => EditorView.decorations.from(field, value => value.decorations)
    });

    function moveLiveLine(view, direction, extend = false) {
        const { state } = view;
        const formatted = state.field(renderingField, false);
        if (!formatted) return false;
        const forward = direction > 0;
        const { doc } = state;
        const ranges = state.selection.ranges.map(range => {
            if (!extend && !range.empty) return EditorSelection.cursor(forward ? range.to : range.from);
            if (extend && range.undirectional && (range.head >= range.anchor) !== forward) {
                range = EditorSelection.range(range.head, range.anchor);
            }
            const line = doc.lineAt(range.head);
            const adjacent = line.number + direction;
            const moved = view.inView ? view.moveVertically(range, forward) : range;
            let target = doc.lineAt(moved.head);
            let head = moved.head;
            // The visual motion can jump from one edge of a rendered block
            // to the other. Step into its source while keeping soft wrapping.
            if ((target.number - line.number) * direction > 1 || (head - range.head) * direction <= 0) {
                if (adjacent >= 1 && adjacent <= doc.lines) {
                    target = doc.line(adjacent);
                    const column = Math.min(range.head - line.from, target.length);
                    head = target.from + (column > 0 ? findClusterBreak(target.text, column - 1, true, true) : 0);
                } else {
                    target = line;
                    head = forward ? line.to : line.from;
                }
            }
            if (target.number !== line.number) {
                const atEdge = block => head === block.from || head === block.to;
                const block = formatted.tables.find(atEdge)
                    ?? formatted.matches.find(match => match.block && match.render.html && atEdge(match));
                if (block) {
                    const column = head - target.from;
                    head = target.from + findClusterBreak(target.text, column, head === block.from, true);
                }
            }
            return extend
                ? EditorSelection.range(range.anchor, head, moved.goalColumn, undefined, moved.assoc)
                : EditorSelection.cursor(head, moved.assoc, undefined, moved.goalColumn);
        });
        const selection = EditorSelection.create(ranges, state.selection.mainIndex);
        if (!selection.eq(state.selection, true)) {
            view.dispatch({ selection, scrollIntoView: true, userEvent: "select" });
        }
        return true;
    }

    function range(selection) {
        return { from: selection.main.from, to: selection.main.to };
    }

    function record(update) {
        for (const transaction of update.transactions) {
            if (!transaction.docChanged || transaction.annotation(fromApp)) continue;
            const changes = [];
            transaction.changes.iterChanges((from, to, _, __, insert) => {
                changes.push({ from, to, text: insert.toString() });
            });
            send({
                kind: "edit", changes, source: linux ? transaction.newDoc.toString() : undefined,
                before: range(transaction.startState.selection), after: range(transaction.newSelection),
                stroke: lastKey && performance.now() - lastKey.time < 160
                    && (codeEditor || transaction.isUserEvent("input") || transaction.isUserEvent("delete"))
                    && !transaction.isUserEvent("input.paste") ? lastKey.stroke : ""
            }).catch(console.error);
            lastKey = undefined;
        }
    }

    function setDocument(source, nextGeneration, selection) {
        if (!view || nextGeneration < generation) return;
        generation = nextGeneration;
        const anchor = Math.min(selection.from, source.length);
        const head = Math.min(selection.to, source.length);
        view.dispatch({
            changes: source === view.state.doc.toString() ? undefined : {
                from: 0, to: view.state.doc.length, insert: source
            },
            selection: EditorSelection.single(anchor, head),
            annotations: fromApp.of(true)
        });
    }

    async function command(kind, count = 1) {
        if (waiting || !view) return;
        if (linux && (kind === "undo" || kind === "redo")) {
            const action = kind === "undo" ? undo : redo;
            while (count-- > 0 && action(view)) {}
            return;
        }
        waiting = true;
        try {
            const answer = await send({ kind, count, selection: range(view.state.selection) });
            if (answer?.source !== undefined) setDocument(answer.source, answer.generation, answer.selection);
        } catch (error) {
            console.error(error);
        } finally {
            waiting = false;
        }
    }

    function insertMath(block) {
        if (!view || waiting) return;
        const { from, to } = range(view.state.selection);
        const doc = view.state.doc;
        const leading = block && doc.lineAt(from).from !== from ? "\n\n" : "";
        const trailing = block && doc.lineAt(to).to !== to ? "\n\n" : "";
        const opening = leading + (block ? "$$\n" : "$");
        const ending = (block ? "\n$$" : "$") + trailing;
        view.dispatch({
            changes: { from, to, insert: opening + doc.sliceString(from, to) + ending },
            selection: EditorSelection.single(from + opening.length, to + opening.length),
            userEvent: "input.ribbonMath",
            scrollIntoView: true
        });
        view.focus();
    }

    function setVim(enabled) {
        if (!view || !codeEditor) return;
        view.dispatch({ effects: vimMode.reconfigure(enabled ? vimBindings : []) });
        view.focus();
    }

    function setRendered(enabled) {
        if (!view || codeEditor) return;
        view.dispatch({ effects: markdownStyle.reconfigure(enabled ? renderingField : []) });
    }

    function insertAttachment(link, selection) {
        if (!view || codeEditor) return;
        const { from, to } = selection ?? range(view.state.selection);
        if (from < 0 || from > to || to > view.state.doc.length) return;
        view.dispatch({
            changes: { from, to, insert: link },
            selection: { anchor: from + link.length },
            userEvent: "input.paste",
            scrollIntoView: true
        });
        view.focus();
    }

    function captureTypingSound(event) {
        if (event.metaKey || event.ctrlKey || event.isComposing || !event.target.closest(".cm-content")) return;
        const stroke = ({ Enter: "returnKey", Backspace: "backspace", Delete: "backspace", " ": "space" })[event.key]
            ?? (event.key.length === 1 ? "key" : "");
        lastKey = stroke ? { stroke, time: performance.now() } : undefined;
    }

    function pasteTarget() {
        if (codeEditor || !view || !view.contentDOM.contains(document.activeElement)) return null;
        return range(view.state.selection);
    }

    function pasteAttachment(event) {
        const selection = pasteTarget();
        if (!selection || !Array.from(event.clipboardData?.items ?? []).some(item => item.type.startsWith("image/"))) return;
        event.preventDefault();
        send({ kind: "pasteImage", selection }).catch(console.error);
    }

    function start(source, nextGeneration, selection, fontSize, python, vimEnabled, rendered = true) {
        if (view) {
            setDocument(source, nextGeneration, selection);
            return;
        }
        generation = nextGeneration;
        codeEditor = python;
        const parent = document.getElementById("editor");
        if (python) {
            parent.classList.add("code-editor");
            parent.setAttribute("aria-label", "Python Code");
            document.title = "Python Code";
        }
        parent.addEventListener("keydown", captureTypingSound, { capture: true });
        if (!python) parent.addEventListener("paste", pasteAttachment, { capture: true });
        view = new EditorView({
            parent,
            doc: source,
            selection: EditorSelection.single(Math.min(selection.from, source.length), Math.min(selection.to, source.length)),
            extensions: [
                python ? [
                    pythonLanguage, syntaxHighlighting(classHighlighter), lineNumbers(),
                    indentUnit.of("    "), EditorState.tabSize.of(4),
                    codeFont.of([]),
                    vimMode.of(vimEnabled ? vimBindings : [])
                ] : [markdownStyle.of(rendered ? renderingField : []), EditorView.lineWrapping],
                linux ? history() : [],
                EditorView.contentAttributes.of({
                    "aria-label": python ? "Python code editor" : "Live Markdown editor",
                    spellcheck: "false", autocapitalize: "off", autocorrect: "off"
                }),
                EditorState.changeFilter.of(transaction => !waiting || transaction.annotation(fromApp) === true),
                EditorView.updateListener.of(record),
                search({ top: true }),
                keymap.of([
                    { key: "Mod-z", run: () => { command("undo"); return true; } },
                    { key: "Mod-Shift-z", run: () => { command("redo"); return true; } },
                    ...(linux ? [{ key: "Mod-y", run: () => { command("redo"); return true; } }] : []),
                    { key: "Mod-f", run: openSearchPanel },
                    { key: "Mod-g", run: findNext },
                    { key: "Mod-Shift-g", run: findPrevious },
                    { key: "Escape", run: editor => closeSearchPanel(editor) || (command("escape"), true) },
                    { key: "ArrowUp", run: editor => moveLiveLine(editor, -1), shift: editor => moveLiveLine(editor, -1, true) },
                    { key: "ArrowDown", run: editor => moveLiveLine(editor, 1), shift: editor => moveLiveLine(editor, 1, true) },
                    ...(python ? [indentWithTab] : []),
                    ...defaultKeymap
                ])
            ]
        });
        setSize(fontSize);
    }

    function setSize(size) {
        const fontSize = size + "px";
        if (codeEditor) {
            // A theme change tells CodeMirror to remeasure lines and reposition the gutter.
            view.dispatch({ effects: codeFont.reconfigure(EditorView.theme({
                "&": { "--editor-size": fontSize }
            })) });
        } else {
            document.documentElement.style.setProperty("--editor-size", fontSize);
        }
    }

    window.ribbonLiveEditor = {
        start, setDocument, setSize, insertMath, command, setVim, pasteTarget, setRendered, insertAttachment,
        focus: () => view?.focus(),
        find: action => view && ({ show: openSearchPanel, next: findNext, previous: findPrevious })[action]?.(view),
        finish: () => view ? command("leave") : Promise.resolve()
    };
})();
