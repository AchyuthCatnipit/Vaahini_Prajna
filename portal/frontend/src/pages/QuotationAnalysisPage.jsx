import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Box, Chip, Stack, Typography } from "@mui/material";
import DataGrid from "../components/AppGrid";
import api, { errorText } from "../api";
import PageHeader from "../components/PageHeader";
import DetailActions from "../components/DetailActions";
import { SectionCard, StatTile } from "../components/Section";
import UnreadQuotations from "../components/UnreadQuotations";
import { dt, inr, num } from "../utils/format";

const TONES = { waiting: "warning", approved: "success", rejected: "error" };

export function AnalysisStatus({ status, label }) {
  return (
    <Chip
      size="small"
      label={label}
      color={TONES[status] || "default"}
      variant={status === "waiting" ? "filled" : "outlined"}
      sx={{ fontWeight: 600 }}
    />
  );
}

export default function QuotationAnalysisPage() {
  const navigate = useNavigate();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    setRefresh((n) => n + 1);
    try {
      setRows((await api.get("/analysis")).data);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  const count = (s) => rows.filter((r) => r.status === s).length;

  return (
    <Stack spacing={1.5}>
      <PageHeader
        title="Quotation Analysis"
        subtitle="AI comparison of every supplier quotation - price, specification and commercial terms"
        onRefresh={load}
        actions={<DetailActions backTo="/purchase" />}
      />
      {error && <Alert severity="error">{error}</Alert>}
      <Box
        sx={{
          display: "grid",
          gap: 1.5,
          gridTemplateColumns: { xs: "repeat(2, 1fr)", md: "repeat(4, 1fr)" },
        }}
      >
        <StatTile label="Comparisons" value={num(rows.length)} />
        <StatTile
          label="Waiting for approval"
          value={num(count("waiting"))}
          tone={count("waiting") ? "warn" : undefined}
        />
        <StatTile label="Approved" value={num(count("approved"))} tone="good" />
        <StatTile label="Rejected" value={num(count("rejected"))} />
      </Box>
      <UnreadQuotations refresh={refresh} />
      <SectionCard title="All Comparisons">
        <Box sx={{ height: "calc(100vh - 380px)", minHeight: 420 }}>
          <DataGrid
            rows={rows}
            loading={loading}
            density="compact"
            disableRowSelectionOnClick
            getRowHeight={() => "auto"}
            onRowClick={(p) => navigate(`/purchase/analysis/${p.id}`)}
            sx={{
              border: 0,
              "& .MuiDataGrid-row": { cursor: "pointer" },
              "& .MuiDataGrid-cell": {
                py: 0.75,
                display: "flex",
                alignItems: "center",
              },
            }}
            columns={[
              {
                field: "created",
                headerName: "Compared",
                width: 175,
                renderCell: (p) => dt(p.row.created),
              },
              {
                field: "status_label",
                headerName: "Status",
                width: 250,
                renderCell: (p) => (
                  <AnalysisStatus
                    status={p.row.status}
                    label={p.row.status_label}
                  />
                ),
              },
              {
                field: "products",
                headerName: "Products",
                flex: 1,
                minWidth: 200,
                valueGetter: (v) => (v || []).join(", "),
                renderCell: (p) => (
                  <Typography variant="body2" sx={{ whiteSpace: "normal" }}>
                    {p.row.products.join(", ")}
                  </Typography>
                ),
              },
              {
                field: "quotes",
                headerName: "Quotations",
                width: 100,
                type: "number",
              },
              {
                field: "recommended",
                headerName: "Recommended",
                flex: 1,
                minWidth: 170,
                valueGetter: (v) => (v || []).join(", "),
              },
              {
                field: "total",
                headerName: "Total incl. GST",
                width: 140,
                type: "number",
                renderCell: (p) => inr(p.row.total),
              },
              {
                field: "mismatches",
                headerName: "Spec mismatches",
                width: 150,
                type: "number",
              },
              {
                field: "warnings",
                headerName: "Warnings",
                width: 95,
                type: "number",
              },
            ]}
          />
        </Box>
      </SectionCard>
    </Stack>
  );
}
