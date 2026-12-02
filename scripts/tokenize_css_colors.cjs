const fs = require("node:fs");
const path = require("node:path");
const postcss = require("postcss");
const valueParser = require("postcss-value-parser");

const root = path.resolve(__dirname, "..");
const staticDirectory = path.join(root, "trees", "static", "trees");
const sourceDirectory = path.join(root, "trees", "static_src", "trees");
const appearancePath = path.join(staticDirectory, "appearance.css");
const startMarker = "/* generated-static-color-tokens:start */";
const endMarker = "/* generated-static-color-tokens:end */";
const appearance = fs.readFileSync(appearancePath, "utf8");
const start = appearance.indexOf(startMarker);
const end = appearance.indexOf(endMarker);

if (start < 0 || end < start) {
    throw new Error("Appearance stylesheet is missing its generated color-token markers.");
}

const tokenBlock = appearance.slice(start + startMarker.length, end);
const tokens = new Map();
for (const match of tokenBlock.matchAll(/(--color-[\w-]+)\s*:\s*([^;]+);/g)) {
    tokens.set(match[1], match[2].trim());
}

const semanticTokens = new Map([
    ["#ffffff", "--color-white"],
    ["#000000", "--color-black"],
]);
const keywords = new Set([
    "aqua", "black", "blue", "fuchsia", "gray", "green", "lime", "maroon",
    "navy", "olive", "orange", "purple", "red", "silver", "teal", "white",
    "yellow", "transparent",
]);
const additions = new Map();
const checkOnly = process.argv.includes("--check");
const stylesheetPaths = [
    ...cssFiles(staticDirectory).filter((filePath) =>
        !["appearance.css", "bootstrap.min.css"].includes(path.basename(filePath))
    ),
    ...cssFiles(sourceDirectory),
];

function normalizeHex(value) {
    const hex = value.toLowerCase().slice(1);
    if (hex.length === 3 || hex.length === 4) {
        return `#${[...hex].map((digit) => `${digit}${digit}`).join("")}`;
    }
    return `#${hex}`;
}

function hash(value) {
    let result = 2166136261;
    for (const character of value) {
        result ^= character.charCodeAt(0);
        result = Math.imul(result, 16777619);
    }
    return (result >>> 0).toString(16).padStart(8, "0");
}

function addToken(name, value) {
    const existing = tokens.get(name);
    if (existing && existing !== value) {
        throw new Error(`CSS color token collision for ${name}.`);
    }
    if (!existing) {
        tokens.set(name, value);
        additions.set(name, value);
    }
    return name;
}

function tokenForHex(raw) {
    const value = normalizeHex(raw);
    if (semanticTokens.has(value)) return semanticTokens.get(value);
    const name = `--color-palette-${value.slice(1)}`;
    return addToken(name, value);
}

function tokenForKeyword(raw) {
    const keyword = raw.toLowerCase();
    if (keyword === "white" || keyword === "black") return `--color-${keyword}`;
    return addToken(`--color-keyword-${keyword}`, keyword);
}

function tokenForFunction(raw) {
    const normalized = raw.replace(/\s+/g, " ").trim().toLowerCase();
    return addToken(`--color-effect-${hash(normalized)}`, raw);
}

function replaceColorValues(value) {
    const parsed = valueParser(value);
    parsed.walk((node) => {
        if (node.type === "function" && node.value.toLowerCase() === "url") {
            return false;
        }
        if (node.type === "word" && /^#[\da-f]{3,8}$/i.test(node.value)) {
            node.type = "word";
            node.value = `var(${tokenForHex(node.value)})`;
            return false;
        }
        if (
            node.type === "word" &&
            keywords.has(node.value.toLowerCase()) &&
            node.value.toLowerCase() !== "transparent"
        ) {
            node.type = "word";
            node.value = `var(${tokenForKeyword(node.value)})`;
            return false;
        }
        if (node.type === "word" && node.value.toLowerCase() === "transparent") {
            node.type = "word";
            node.value = `var(${addToken("--color-transparent", "transparent")})`;
            return false;
        }
        if (
            node.type === "function" &&
            ["rgb", "rgba", "hsl", "hsla"].includes(node.value.toLowerCase())
        ) {
            const raw = valueParser.stringify(node);
            if (/\bvar\(/i.test(raw)) return false;
            node.type = "word";
            node.value = `var(${tokenForFunction(raw)})`;
            node.nodes = [];
            return false;
        }
        return undefined;
    });
    return parsed.toString();
}

function cssFiles(directory) {
    return fs.readdirSync(directory, {withFileTypes: true})
        .filter((entry) => entry.isFile() && entry.name.endsWith(".css"))
        .map((entry) => path.join(directory, entry.name));
}

function processStylesheet(filePath) {
    const violations = [];
    const stylesheet = postcss.parse(fs.readFileSync(filePath, "utf8"), {from: filePath});
    stylesheet.walkDecls((declaration) => {
        if (!checkOnly) {
            declaration.value = replaceColorValues(declaration.value);
            return;
        }
        const parsed = valueParser(declaration.value);
        parsed.walk((node) => {
            if (
                (node.type === "word" && /^#[\da-f]{3,8}$/i.test(node.value)) ||
                (node.type === "word" && keywords.has(node.value.toLowerCase())) ||
                (node.type === "function" &&
                    ["rgb", "rgba", "hsl", "hsla"].includes(node.value.toLowerCase()) &&
                    !/\bvar\(/i.test(valueParser.stringify(node)))
            ) {
                violations.push(`${path.relative(root, filePath)}: ${declaration.prop}`);
            }
        });
    });
    if (!checkOnly) fs.writeFileSync(filePath, stylesheet.toString());
    return violations;
}

const violations = stylesheetPaths.flatMap(processStylesheet);
if (checkOnly && violations.length) {
    throw new Error(`Hard-coded CSS colors remain:\n${violations.join("\n")}`);
}

if (checkOnly) process.exit(0);

const generatedTokens = [...tokens.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([name, value]) => `  ${name}: ${value};`)
    .join("\n");
const updatedAppearance = [
    appearance.slice(0, start),
    startMarker,
    "\n:root {\n",
    generatedTokens,
    "\n}\n",
    appearance.slice(end),
].join("");
fs.writeFileSync(appearancePath, updatedAppearance);
