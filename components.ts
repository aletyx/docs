import { defineComponents } from "blume";

export default defineComponents({
  layout: {
    // Keeps a #section link on its heading while the page's images load (see the component).
    PageFooter: "./components/AnchorScroll.astro",
  },
});
