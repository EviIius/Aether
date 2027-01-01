import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { defineConfig } from "vite";
import { fakeAppURL } from "./test-runtime";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";
import { PALETTE_IDS, paletteIcons } from "./src/lib/palettes";
/** pdf.js's fonts and its image decoders, served at /pdfjs/ (the file reader's PDFs). */
const PDFJS = ["standard_fonts", "wasm"];
function pdfjsAssets() {
  const root = fileURLToPath(
    new URL("./node_modules/pdfjs-dist/", import.meta.url),
  );
  return {
    name: "aether-pdfjs-assets",
    configureServer(server: {
      middlewares: {
        use: (
          path: string,
          handler: (
            req: { url?: string },
            res: {
              setHeader: (k: string, v: string) => void;
              end: (b: Buffer) => void;
            },
            next: () => void,
          ) => void,
        ) => void;
      };
    }) {
      server.middlewares.use("/pdfjs", (req, res, next) => {
        const [dir, file] = (req.url ?? "")
          .split("?")[0]
          .split("/")
          .filter(Boolean);
        if (!PDFJS.includes(dir) || !file || file.includes("..")) return next();
        try {
          res.setHeader(
            "Content-Type",
            file.endsWith(".js")
              ? "text/javascript"
              : "application/octet-stream",
          );
          res.end(readFileSync(`${root}${dir}/${file}`));
        } catch {
          next();
        }
      });
    },
    generateBundle(this: {
      emitFile: (file: {
        type: "asset";
        fileName: string;
        source: Buffer;
      }) => void;
    }) {
      for (const dir of PDFJS)
        for (const file of readdirSync(`${root}${dir}`))
          this.emitFile({
            type: "asset",
            fileName: `pdfjs/${dir}/${file}`,
            source: readFileSync(`${root}${dir}/${file}`),
          });
    },
  };
}

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    pdfjsAssets(),
    {
      name: "workbench-pwa",
      apply: "build",
      generateBundle(_, bundle) {
        const hash = createHash("sha256");
        for (const name of Object.keys(bundle).sort()) {
          const file = bundle[name];
          hash
            .update(name)
            .update(file.type === "chunk" ? file.code : file.source);
        }
        const precache = [
          "/index.html",
          "/theme-init.js",
          "/fonts/Geist-Variable.woff2",
          "/fonts/Newsreader-Variable.woff2",
          "/manifest.webmanifest",
          "/icons/icon-192.png",
          "/icons/icon-512.png",
          "/icons/maskable-512.png",
          "/icons/apple-touch-icon.png",
        ];
        for (const id of PALETTE_IDS) {
          const icons = paletteIcons(id);
          precache.push(icons.svg, icons.touch, icons.manifest);
          if (id !== "cobalt") {
            for (const name of [
              "icon-192.png",
              "icon-512.png",
              "maskable-512.png",
            ])
              precache.push(`/icons/${id}/${name}`);
          }
        }
        for (const file of Object.values(bundle)) {
          if (file.type === "chunk" && file.isEntry) {
            precache.push(
              "/" + file.fileName,
              ...file.imports.map((name) => "/" + name),
            );
          }
          if (
            file.type === "asset" &&
            file.fileName.startsWith("assets/index-") &&
            file.fileName.endsWith(".css")
          )
            precache.push("/" + file.fileName);
        }
        for (const name of precache.filter(
          (name) => !name.startsWith("/assets/") && name !== "/index.html",
        )) {
          hash
            .update(name)
            .update(readFileSync(new URL("./public" + name, import.meta.url)));
        }
        hash.update(
          readFileSync(new URL("./service-worker.js", import.meta.url)),
        );
        hash.update(readFileSync(new URL("./index.html", import.meta.url)));
        const source = readFileSync(
          new URL("./service-worker.js", import.meta.url),
          "utf8",
        )
          .replace("__BUILD__", hash.digest("hex").slice(0, 16))
          .replace("__PRECACHE__", JSON.stringify([...new Set(precache)]));
        this.emitFile({ type: "asset", fileName: "sw.js", source });
      },
    },
  ],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    manifest: true,
    assetsInlineLimit: 0,
    // Keep the existing first-load code together for compression. Only the
    // entry's static dependency tree matches; the Studio/canvas stays lazy.
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [{ name: "initial-core", tags: ["$initial"] }],
        },
      },
    },
    outDir: "../server/app/static",
    emptyOutDir: true,
  },
  server: {
    proxy: Object.fromEntries(
      // What Aether answers, and the pages of the full editors.
      ["/api", "/craft"].map((path) => [
        path,
        {
          target:
            process.env.WORKBENCH_E2E === "1"
              ? fakeAppURL
              : "http://127.0.0.1:8787",
          changeOrigin: false,
          ws: path === "/api", // The browser's live view.
        },
      ]),
    ),
  },
});
