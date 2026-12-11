import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useLayoutEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { RgAbout, RgEvaluationPage, RgHome, RgLanding, RgLayout, RgResultPage } from "./features/rg";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      staleTime: 60_000,
    },
  },
});

/** Start each new page at the top; query-only changes (such as `?item=` selection) keep the scroll position. */
function ScrollToTopOnPageChange() {
  const { pathname } = useLocation();
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ScrollToTopOnPageChange />
        <Routes>
          <Route path="/rg" element={<RgLayout />}>
            <Route index element={<RgLanding />} />
            <Route path="start" element={<RgHome />} />
            <Route path="about" element={<RgAbout />} />
            <Route path="evaluation" element={<RgEvaluationPage />} />
            <Route path=":pairId/doc/:docId" element={<RgResultPage />} />
            <Route path=":pairId/analysis/:analysisId" element={<RgResultPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/rg" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
