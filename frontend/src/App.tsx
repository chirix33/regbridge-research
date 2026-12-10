import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { RgAbout, RgEvaluationPage, RgHome, RgLayout, RgResultPage } from "./features/rg";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      staleTime: 60_000,
    },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/rg" element={<RgLayout />}>
            <Route index element={<RgHome />} />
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
