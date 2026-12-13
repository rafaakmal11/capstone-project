import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { CctvProbeResponse, PantauSemarCatalog, VideoSourceItem } from "../types/traffic";
import { PlayIcon } from "./Icons";
import { StateBanner } from "./StateBanner";

type Tab = "pantausemar" | "custom";

interface CctvConnectPanelProps {
  sources: VideoSourceItem[];
  disabled?: boolean;
  onSourcesChanged: (selectId?: string) => Promise<void> | void;
  onStartLive: (source: string, name: string) => Promise<void>;
  onClose?: () => void;
}

const URL_TEMPLATES: { label: string; url: string }[] = [
  { label: "Hikvision RTSP", url: "rtsp://user:password@192.168.1.64:554/Streaming/Channels/101" },
  { label: "Dahua RTSP", url: "rtsp://user:password@192.168.1.108:554/cam/realmonitor?channel=1&subtype=0" },
  { label: "TP-Link Tapo RTSP", url: "rtsp://user:password@192.168.1.50:554/stream1" },
  { label: "HTTP MJPEG", url: "http://192.168.1.50:8080/video" },
  { label: "HLS .m3u8", url: "https://example.com/camera/index.m3u8" },
];

function errText(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

export function CctvConnectPanel({
  sources,
  disabled = false,
  onSourcesChanged,
  onStartLive,
  onClose,
}: CctvConnectPanelProps) {
  const [tab, setTab] = useState<Tab>("pantausemar");
  const [feedback, setFeedback] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [category, setCategory] = useState("lalin");
  const [page, setPage] = useState(1);
  const [queryInput, setQueryInput] = useState("");
  const [query, setQuery] = useState("");
  const [catalog, setCatalog] = useState<PantauSemarCatalog | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  const [camName, setCamName] = useState("");
  const [camUrl, setCamUrl] = useState("");
  const [probe, setProbe] = useState<CctvProbeResponse | null>(null);

  const savedCctv = sources.filter((s) => s.source_type === "cctv");
  const locked = disabled || busy !== null;

  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError(null);
    try {
      const res = await api.listPantauSemar({ category, page, q: query || undefined });
      setCatalog(res);
    } catch (err) {
      setCatalog(null);
      setCatalogError(errText(err, "Could not load the PANTAUSEMAR camera list."));
    } finally {
      setCatalogLoading(false);
    }
  }, [category, page, query]);

  useEffect(() => {
    if (tab !== "pantausemar") return;
    void loadCatalog();
  }, [tab, loadCatalog]);

  const run = async (key: string, task: () => Promise<void>) => {
    setBusy(key);
    setFeedback(null);
    try {
      await task();
    } catch (err) {
      setFeedback({ kind: "error", text: errText(err, "The action failed.") });
    } finally {
      setBusy(null);
    }
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setQuery(queryInput.trim());
  };

  const handleSaveCamera = (name: string, url: string, verify: boolean, key: string) =>
    run(key, async () => {
      const item = await api.createCctv(name, url, verify);
      await onSourcesChanged(item.id);
      setFeedback({ kind: "success", text: `Saved "${name}" to your video sources.` });
    });

  const handleTest = () =>
    run("probe", async () => {
      setProbe(null);
      const res = await api.probeCctv(camUrl.trim());
      setProbe(res);
    });

  const handleStartCustom = () =>
    run("start-custom", async () => {
      await onStartLive(camUrl.trim(), camName.trim() || "CCTV Live");
    });

  const handleDeleteSaved = (item: VideoSourceItem) =>
    run(`del-${item.id}`, async () => {
      const id = Number(item.id.split(":")[1]);
      await api.deleteCctv(id);
      await onSourcesChanged();
      setFeedback({ kind: "success", text: `Removed "${item.label}".` });
    });

  const tabClass = (active: boolean) => (active ? "btn-primary" : "btn-secondary");

  return (
    <section aria-label="Connect a CCTV camera" className="panel-surface p-4 sm:p-5 flex flex-col gap-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold m-0">Connect a CCTV camera</h2>
          <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
            Pick a public Semarang city camera, or enter the stream address of your own IP camera.
          </p>
        </div>
        {onClose ? (
          <button type="button" onClick={onClose} className="btn-secondary self-start">
            Close
          </button>
        ) : null}
      </div>

      <div role="tablist" aria-label="CCTV source type" className="flex flex-wrap gap-2">
        <button
          type="button"
          role="tab"
          id="cctv-tab-pantausemar"
          aria-selected={tab === "pantausemar"}
          aria-controls="cctv-panel-pantausemar"
          onClick={() => setTab("pantausemar")}
          className={tabClass(tab === "pantausemar")}
        >
          PANTAUSEMAR Kota Semarang
        </button>
        <button
          type="button"
          role="tab"
          id="cctv-tab-custom"
          aria-selected={tab === "custom"}
          aria-controls="cctv-panel-custom"
          onClick={() => setTab("custom")}
          className={tabClass(tab === "custom")}
        >
          Custom CCTV URL
        </button>
      </div>

      {feedback ? (
        <StateBanner
          variant={feedback.kind}
          title={feedback.kind === "error" ? "Could not connect" : "Done"}
          description={feedback.text}
          action={
            <button type="button" onClick={() => setFeedback(null)} className="btn-secondary">
              Dismiss
            </button>
          }
        />
      ) : null}

      {tab === "pantausemar" ? (
        <div
          role="tabpanel"
          id="cctv-panel-pantausemar"
          aria-labelledby="cctv-tab-pantausemar"
          className="flex flex-col gap-4"
        >
          <div className="grid grid-cols-1 md:grid-cols-[minmax(200px,260px)_1fr] gap-3 items-end">
            <div>
              <label htmlFor="pantau-category" className="block text-sm font-semibold mb-1.5">
                Camera category
              </label>
              <select
                id="pantau-category"
                className="control-input"
                value={category}
                onChange={(e) => {
                  setCategory(e.target.value);
                  setPage(1);
                }}
              >
                {(catalog?.categories ?? [{ key: "lalin", label: "Pantau Lalu Lintas (ATCS)" }]).map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-2 sm:items-end">
              <div className="flex-1">
                <label htmlFor="pantau-search" className="block text-sm font-semibold mb-1.5">
                  Search by street name
                </label>
                <input
                  id="pantau-search"
                  type="search"
                  className="control-input"
                  placeholder="Example: Bangkong, Kalibanteng, Pandanaran"
                  value={queryInput}
                  onChange={(e) => setQueryInput(e.target.value)}
                />
              </div>
              <button type="submit" className="btn-secondary" disabled={catalogLoading}>
                Search
              </button>
            </form>
          </div>

          {catalogLoading ? (
            <StateBanner
              variant="loading"
              title="Loading cameras"
              description="Fetching the public camera list from pantausemar.semarangkota.go.id."
            />
          ) : catalogError ? (
            <StateBanner
              variant="error"
              title="PANTAUSEMAR is not reachable"
              description={catalogError}
              action={
                <button type="button" onClick={() => void loadCatalog()} className="btn-primary">
                  Try again
                </button>
              }
            />
          ) : catalog && catalog.cameras.length === 0 ? (
            <StateBanner
              variant="empty"
              title="No cameras found"
              description={query ? `No camera title contains "${query}".` : "This category has no cameras right now."}
            />
          ) : catalog ? (
            <>
              <p className="text-sm m-0" style={{ color: "var(--text-secondary)" }}>
                {catalog.total_streams} camera{catalog.total_streams === 1 ? "" : "s"} in {catalog.category_label}
                {catalog.total_pages > 1 ? `, page ${catalog.page} of ${catalog.total_pages}` : ""}
              </p>
              <ul className="list-none m-0 p-0 grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {catalog.cameras.map((cam) => {
                  const friendly = `PANTAUSEMAR: ${cam.title}`;
                  const alreadySaved = savedCctv.some((s) => s.masked_url === cam.stream_url);
                  return (
                    <li
                      key={cam.id}
                      className="flex flex-col gap-2 p-3 rounded-[6px]"
                      style={{ border: "1px solid var(--border-subtle)", backgroundColor: "var(--bg-elevated)" }}
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-semibold m-0 break-words">{cam.title}</p>
                        <p className="text-sm m-0" style={{ color: "var(--text-secondary)" }}>
                          Status: {cam.status}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          className="btn-primary"
                          disabled={locked}
                          onClick={() =>
                            void run(`live-${cam.id}`, async () => {
                              await onStartLive(cam.stream_url, friendly);
                            })
                          }
                        >
                          <PlayIcon />
                          <span>{busy === `live-${cam.id}` ? "Connecting..." : "Monitor Live"}</span>
                        </button>
                        <button
                          type="button"
                          className="btn-secondary"
                          disabled={locked || alreadySaved}
                          onClick={() => void handleSaveCamera(friendly, cam.stream_url, false, `save-${cam.id}`)}
                        >
                          {alreadySaved ? "Saved" : busy === `save-${cam.id}` ? "Saving..." : "Save to Sources"}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
              {catalog.total_pages > 1 ? (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={catalogLoading || catalog.page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={catalogLoading || catalog.page >= catalog.total_pages}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next
                  </button>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      ) : (
        <div
          role="tabpanel"
          id="cctv-panel-custom"
          aria-labelledby="cctv-tab-custom"
          className="flex flex-col gap-4"
        >
          <div className="grid grid-cols-1 md:grid-cols-[minmax(180px,280px)_1fr] gap-3">
            <div>
              <label htmlFor="cctv-name" className="block text-sm font-semibold mb-1.5">
                Camera name
              </label>
              <input
                id="cctv-name"
                type="text"
                className="control-input"
                maxLength={160}
                placeholder="Example: Front gate"
                value={camName}
                onChange={(e) => setCamName(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="cctv-url" className="block text-sm font-semibold mb-1.5">
                Stream URL (RTSP, HTTP MJPEG, or HLS)
              </label>
              <input
                id="cctv-url"
                type="text"
                inputMode="url"
                autoComplete="off"
                spellCheck={false}
                className="control-input"
                placeholder="rtsp://user:password@192.168.1.64:554/Streaming/Channels/101"
                value={camUrl}
                onChange={(e) => {
                  setCamUrl(e.target.value);
                  setProbe(null);
                }}
              />
            </div>
          </div>

          <div>
            <p className="text-sm font-semibold m-0 mb-1.5">Fill in an address format</p>
            <div className="flex flex-wrap gap-2">
              {URL_TEMPLATES.map((t) => (
                <button
                  key={t.label}
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setCamUrl(t.url);
                    setProbe(null);
                  }}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <p className="text-sm m-0 mt-2" style={{ color: "var(--text-secondary)" }}>
              These are format examples. Replace the user, password, IP address, and path with your camera's values.
              Passwords are never shown again after you save or start.
            </p>
          </div>

          {probe ? (
            <StateBanner
              variant="success"
              title="Camera reachable"
              description={`${probe.masked_url} sends ${probe.metadata.width}x${probe.metadata.height} video at about ${probe.metadata.fps.toFixed(1)} FPS.`}
            />
          ) : null}

          <div className="flex flex-wrap gap-2.5">
            <button
              type="button"
              className="btn-secondary"
              disabled={locked || !camUrl.trim()}
              onClick={() => void handleTest()}
            >
              {busy === "probe" ? "Testing..." : "Test Connection"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={locked || !camUrl.trim() || !camName.trim()}
              onClick={() => void handleSaveCamera(camName.trim(), camUrl.trim(), true, "save-custom")}
            >
              {busy === "save-custom" ? "Saving..." : "Save Camera"}
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={locked || !camUrl.trim()}
              onClick={() => void handleStartCustom()}
            >
              <PlayIcon />
              <span>{busy === "start-custom" ? "Connecting..." : "Start Live"}</span>
            </button>
          </div>
        </div>
      )}

      <div className="flex flex-col gap-2">
        <h3 className="text-base font-semibold m-0">Saved cameras</h3>
        {savedCctv.length === 0 ? (
          <p className="text-sm m-0" style={{ color: "var(--text-secondary)" }}>
            No saved cameras yet. Use Save to Sources or Save Camera to keep one for next time.
          </p>
        ) : (
          <ul className="list-none m-0 p-0 flex flex-col gap-2">
            {savedCctv.map((item) => (
              <li
                key={item.id}
                className="flex flex-col gap-2 p-3 rounded-[6px] sm:flex-row sm:items-center sm:justify-between"
                style={{ border: "1px solid var(--border-subtle)", backgroundColor: "var(--bg-elevated)" }}
              >
                <div className="min-w-0">
                  <p className="text-sm font-semibold m-0 break-words">{item.label}</p>
                  <p className="text-sm m-0 break-all" style={{ color: "var(--text-secondary)" }}>
                    {item.masked_url}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 shrink-0">
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={locked}
                    onClick={() =>
                      void run(`live-${item.id}`, async () => {
                        await onStartLive(item.source, item.label);
                      })
                    }
                  >
                    <PlayIcon />
                    <span>{busy === `live-${item.id}` ? "Connecting..." : "Start Live"}</span>
                  </button>
                  <button
                    type="button"
                    className="btn-danger"
                    disabled={locked}
                    onClick={() => void handleDeleteSaved(item)}
                  >
                    {busy === `del-${item.id}` ? "Deleting..." : "Delete"}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
