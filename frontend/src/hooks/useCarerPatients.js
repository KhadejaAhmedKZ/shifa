import { useEffect, useState } from "react";
import { api } from "../api/client.js";

/**
 * For Primary Carers: the family members who invited them, and which one is
 * selected (remembered across pages). Patients just get their own id.
 */
export function useCarerPatients(user) {
  const isCarer = user?.role === "caregiver";
  const key = `sanadi_carer_patient_${user?.id}`;
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientIdState] = useState(() => {
    if (!isCarer) return user?.id ?? null;
    try { return Number(localStorage.getItem(key)) || null; } catch { return null; }
  });

  useEffect(() => {
    if (!isCarer) return;
    api.carerPatients(user.id).then((list) => {
      setPatients(list);
      setPatientIdState((cur) => (list.some((p) => p.id === cur) ? cur : list[0]?.id ?? null));
    }).catch(() => setPatients([]));
  }, [isCarer, user?.id]);

  const setPatientId = (id) => {
    setPatientIdState(id);
    try { localStorage.setItem(key, String(id)); } catch { /* ignore */ }
  };
  return { isCarer, patients, patientId, setPatientId };
}

export default useCarerPatients;
