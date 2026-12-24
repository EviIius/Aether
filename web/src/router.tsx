import config from "../../shared/config.json";
import { createBrowserRouter, type RouteObject } from "react-router";
import { PageTrouble } from "@/components/app/Guard";
import { LiveAppShell } from "@/components/app/LiveAppShell";
import App from "./App";
/** Pages beside the sidebar: when one can't be drawn, the sidebar and the chat stay. */
const pages = (routes: RouteObject[]) =>
  routes.map((route) => ({
    errorElement: <PageTrouble />,
    ...route,
  })) as RouteObject[];

export const router = createBrowserRouter([
  {
    element: <App />,
    errorElement: <PageTrouble />,
    HydrateFallback: () => (
      <div role="status" className="app-loading">
        <span className="app-loading-mark" aria-hidden />
        <span className="sr-only">Loading {config.APP_NAME}…</span>
      </div>
    ),
    children: [
      {
        element: <LiveAppShell />,
        children: pages([
          { index: true, element: null },
          { path: "/c/:chatId", element: null },
          { path: "/p/:projectId", element: null },
          {
            path: "/images",
            lazy: async () => {
              const { ImagesPage } =
                await import("@/components/images/ImagesPage");
              return { Component: ImagesPage };
            },
          },
          {
            path: "/files",
            lazy: async () => {
              const { FilesPage } =
                await import("@/components/files/FilesPage");
              return { Component: () => <FilesPage /> };
            },
          },
          {
            path: "/meetings/:meetingId?",
            lazy: async () => {
              const { MeetingsRoute } =
                await import("@/components/meetings/MeetingsRoute");
              return { Component: MeetingsRoute };
            },
          },
          {
            path: "/scheduled",
            lazy: async () => {
              const { ScheduledPage } =
                await import("@/components/schedule/ScheduledPage");
              return { Component: () => <ScheduledPage /> };
            },
          },
        ]),
      },
      {
        path: "/design/chat/:chatId?",
        lazy: async () => {
          const { AppShell } = await import("@/components/app/AppShell");
          return { Component: AppShell };
        },
      },
      {
        path: "/design",
        lazy: async () => {
          const [{ AppShell }, { DesignPage }] = await Promise.all([
            import("@/components/app/AppShell"),
            import("@/design/DesignPage"),
          ]);
          return {
            Component: () => (
              <AppShell>
                <DesignPage />
              </AppShell>
            ),
          };
        },
      },
    ],
  },
]);
