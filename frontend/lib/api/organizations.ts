// =============================================================================
// === frontend/lib/api/organizations.ts ===
// Mirrors backend/apps/organizations/serializers.py.
// =============================================================================
import api from "@/lib/api";

export interface Organization {
  id:           string;
  name:         string;
  invoice_code: string;
  phone:        string;
  address:      string;
  logo:         string | null;      // G33-1: a data: URL, ready for <img src>
  plan:         string;
  is_active:    boolean;
  created_at:   string;
}

// G33-1: a big photo is made smaller here first: faster on a slow line, and far below any upload limit on the way.
const SEND_AS_IS = 700 * 1024;
const SEND_SIDE = 800;                                      // the server keeps at most 480

async function lighter(file: File): Promise<Blob> {
  if (file.size <= SEND_AS_IS) return file;
  try {
    const img = await createImageBitmap(file);
    const scale = Math.min(1, SEND_SIDE / Math.max(img.width, img.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.width * scale));
    canvas.height = Math.max(1, Math.round(img.height * scale));
    canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height);
    const type = file.type === "image/jpeg" ? "image/jpeg" : "image/png";      // PNG keeps the transparent background
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, 0.92));
    return blob && blob.size < file.size ? blob : file;
  } catch {
    return file;                                                                // not a picture: the server says so
  }
}

export const organizationsApi = {
  async mine(): Promise<{ organization: Organization; role: string } | null> {
    try {
      const { data } = await api.get("/api/organizations/mine/");
      return { organization: data.organization, role: data.role };
    } catch (err) {
      if ((err as { response?: { status?: number } }).response?.status === 404) return null;   // no company
      throw err;                                                                 // G33-4: no signal is not "no company"
    }
  },
  async update(patch: Partial<Pick<Organization, "name" | "invoice_code" | "phone" | "address">>): Promise<Organization> {
    const { data } = await api.patch("/api/organizations/mine/", patch);
    return data.organization;
  },
  async uploadLogo(file: File): Promise<Organization> {
    const form = new FormData();
    form.append("logo", await lighter(file), "logo");
    const { data } = await api.post("/api/organizations/mine/logo/", form, { timeout: 60000 });
    return data.organization;
  },
  async removeLogo(): Promise<Organization> {
    const { data } = await api.delete("/api/organizations/mine/logo/");
    return data.organization;
  },
};
