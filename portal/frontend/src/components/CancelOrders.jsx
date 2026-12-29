import { useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import BlockIcon from "@mui/icons-material/Block";
import api, { errorText } from "../api";
import { useAuth } from "../auth/AuthContext";
import { can } from "../auth/permissions";

const isRfq = (o) => o.state === "draft" || o.state === "sent";
const isPo = (o) => o.state === "purchase" || o.state === "to approve";

// Cancel button for one or more RFQs / POs. Shows nothing when the user may not cancel any of them.
// orders: [{ id, reference, state, receipt_status? }]
export default function CancelOrders({ orders, onDone, size = "medium" }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [inform, setInform] = useState(true);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState([]);

  const allowed = orders.filter(
    (o) =>
      (isRfq(o) && can(user, "rfq.cancel")) ||
      (isPo(o) &&
        can(user, "po.cancel") &&
        !["partial", "full"].includes(o.receipt_status)),
  );
  if (!allowed.length && !open) return null;

  const hasPo = allowed.some(isPo);
  const what = hasPo ? "PO" : allowed.length > 1 ? "RFQs" : "RFQ";
  const finished = results.length > 0 && !busy;

  const start = () => {
    setReason("");
    setInform(true);
    setResults([]);
    setOpen(true);
  };
  const close = () => {
    setOpen(false);
    if (results.some((r) => r.ok)) onDone?.();
  };
  const run = async () => {
    setBusy(true);
    const out = [];
    for (const o of allowed) {
      try {
        const { data } = await api.post(`/purchase/orders/${o.id}/cancel`, {
          reason,
          inform_vendor: inform,
        });
        out.push({ ok: true, name: o.reference, text: data.message });
      } catch (e) {
        const x = errorText(e);
        out.push({
          ok: false,
          name: o.reference,
          text: Array.isArray(x) ? "Please check the reason" : x,
        });
      }
    }
    setResults(out);
    setBusy(false);
  };

  return (
    <>
      <Button
        size={size}
        color="error"
        variant="outlined"
        startIcon={<BlockIcon />}
        onClick={start}
        sx={{ whiteSpace: "nowrap" }}
      >
        Cancel {what}
      </Button>
      <Dialog
        open={open}
        onClose={busy ? undefined : close}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>
          {finished
            ? "Result"
            : `Cancel ${allowed.map((o) => o.reference).join(", ")}?`}
        </DialogTitle>
        <DialogContent dividers>
          {finished ? (
            <Stack spacing={1}>
              {results.map((r) => (
                <Alert key={r.name} severity={r.ok ? "success" : "error"}>
                  <b>
                    {r.name} {r.ok ? "is cancelled." : "was not cancelled."}
                  </b>{" "}
                  {r.text}
                </Alert>
              ))}
            </Stack>
          ) : (
            <Stack spacing={2}>
              <Typography>
                {hasPo
                  ? "The purchase order and its open delivery are cancelled in the ERP. This cannot be undone here."
                  : "The vendor's quotation will no longer be compared. This cannot be undone here."}
              </Typography>
              <TextField
                autoFocus
                required
                multiline
                minRows={2}
                label="Reason (kept in the order history and audit log)"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                slotProps={{ htmlInput: { maxLength: 300 } }}
              />
              {hasPo && (
                <FormControlLabel
                  control={
                    <Checkbox
                      checked={inform}
                      onChange={(e) => setInform(e.target.checked)}
                    />
                  }
                  label="Email the vendor that the order is cancelled (without the reason)"
                />
              )}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          {finished ? (
            <Button variant="contained" onClick={close}>
              OK
            </Button>
          ) : (
            <>
              <Button onClick={close} disabled={busy}>
                Keep it
              </Button>
              <Button
                color="error"
                variant="contained"
                onClick={run}
                disabled={busy || reason.trim().length < 3}
              >
                {busy ? "Cancelling..." : `Cancel ${what}`}
              </Button>
            </>
          )}
        </DialogActions>
      </Dialog>
    </>
  );
}
