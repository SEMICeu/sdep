// Starts Swagger UI. In a file of its own, so the CSP needs no 'unsafe-inline'.
// The page passes its OpenAPI URL as a data attribute, see api/common/docs_pages.py.
const container = document.getElementById("swagger-ui");

window.ui = SwaggerUIBundle({
  url: container.dataset.openapiUrl,
  dom_id: "#swagger-ui",
  layout: "BaseLayout",
  deepLinking: true,
  showExtensions: true,
  showCommonExtensions: true,
  presets: [SwaggerUIBundle.presets.apis],
});
