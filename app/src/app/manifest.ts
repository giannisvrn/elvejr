import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Elvejr",
    short_name: "Elvejr",
    description: "When is electricity cleanest in Copenhagen? Hour by hour, today and tomorrow.",
    start_url: "/",
    display: "standalone",
    background_color: "#f0e5db",
    theme_color: "#f0e5db",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
