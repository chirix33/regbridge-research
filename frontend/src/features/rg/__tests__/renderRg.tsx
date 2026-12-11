import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { RgAbout, RgEvaluationPage, RgHome, RgLanding, RgLayout, RgResultPage } from "..";

/** Renders the RG routes exactly as App.tsx registers them, with a fresh query cache per test. */
export function renderRg(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/rg" element={<RgLayout />}>
            <Route index element={<RgLanding />} />
            <Route path="start" element={<RgHome />} />
            <Route path="about" element={<RgAbout />} />
            <Route path="evaluation" element={<RgEvaluationPage />} />
            <Route path=":pairId/doc/:docId" element={<RgResultPage />} />
            <Route path=":pairId/analysis/:analysisId" element={<RgResultPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
