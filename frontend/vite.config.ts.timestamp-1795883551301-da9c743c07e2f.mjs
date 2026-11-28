// vite.config.ts
import { defineConfig } from "file:///Users/liuzuodong/Documents/workspace/tick-stock-panel/frontend/node_modules/.pnpm/vite@5.4.21_@types+node@25.9.3/node_modules/vite/dist/node/index.js";
import react from "file:///Users/liuzuodong/Documents/workspace/tick-stock-panel/frontend/node_modules/.pnpm/@vitejs+plugin-react@4.7.0_vite@5.4.21_@types+node@25.9.3_/node_modules/@vitejs/plugin-react/dist/index.js";
import path from "node:path";
var __vite_injected_original_dirname = "/Users/liuzuodong/Documents/workspace/tick-stock-panel/frontend";
var backendHost = process.env.BACKEND_HOST || "127.0.0.1";
var proxyHost = ["0.0.0.0", "::"].includes(backendHost) ? "127.0.0.1" : backendHost;
var backendPort = process.env.BACKEND_PORT || "3018";
var backendTarget = `http://${proxyHost}:${backendPort}`;
var vite_config_default = defineConfig({
  plugins: [react()],
  experimental: {
    // 后端将资源挂到带版本的路径；分块预加载和 CSS 字体也须跟随该路径。
    renderBuiltUrl(_filename, { hostType }) {
      if (hostType !== "html") return { relative: true };
    }
  },
  resolve: {
    alias: {
      "@": path.resolve(__vite_injected_original_dirname, "./src")
    }
  },
  server: {
    host: "0.0.0.0",
    // dev.sh / dev.ps1 会用 CLI --host 覆盖
    port: 3011,
    proxy: {
      // dev 时 /api 转发到与启动脚本相同的 FastAPI 地址
      "/api": {
        target: backendTarget,
        // SSE 端点需要禁用缓冲
        configure: (proxy) => {
          proxy.on("proxyReq", (_proxyReq, req) => {
            if (req.url?.includes("/stream")) {
              _proxyReq.setHeader("Accept", "text/event-stream");
              _proxyReq.setHeader("Cache-Control", "no-cache");
              _proxyReq.setHeader("Connection", "keep-alive");
            }
          });
        }
      },
      "/health": backendTarget
    }
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      output: {
        // 把重型图表库拆到独立 chunk, 避免打进主包 + 让页面按需加载。
        // 用函数形式按 node_modules 路径匹配, 比对象形式更可靠。
        manualChunks(id) {
          if (id.includes("node_modules")) {
            if (id.includes("echarts")) return "echarts";
            if (id.includes("lightweight-charts")) return "lightweight-charts";
          }
        }
      }
    }
  }
});
export {
  vite_config_default as default
};
//# sourceMappingURL=data:application/json;base64,ewogICJ2ZXJzaW9uIjogMywKICAic291cmNlcyI6IFsidml0ZS5jb25maWcudHMiXSwKICAic291cmNlc0NvbnRlbnQiOiBbImNvbnN0IF9fdml0ZV9pbmplY3RlZF9vcmlnaW5hbF9kaXJuYW1lID0gXCIvVXNlcnMvbGl1enVvZG9uZy9Eb2N1bWVudHMvd29ya3NwYWNlL3RpY2stc3RvY2stcGFuZWwvZnJvbnRlbmRcIjtjb25zdCBfX3ZpdGVfaW5qZWN0ZWRfb3JpZ2luYWxfZmlsZW5hbWUgPSBcIi9Vc2Vycy9saXV6dW9kb25nL0RvY3VtZW50cy93b3Jrc3BhY2UvdGljay1zdG9jay1wYW5lbC9mcm9udGVuZC92aXRlLmNvbmZpZy50c1wiO2NvbnN0IF9fdml0ZV9pbmplY3RlZF9vcmlnaW5hbF9pbXBvcnRfbWV0YV91cmwgPSBcImZpbGU6Ly8vVXNlcnMvbGl1enVvZG9uZy9Eb2N1bWVudHMvd29ya3NwYWNlL3RpY2stc3RvY2stcGFuZWwvZnJvbnRlbmQvdml0ZS5jb25maWcudHNcIjtpbXBvcnQgeyBkZWZpbmVDb25maWcgfSBmcm9tICd2aXRlJ1xuaW1wb3J0IHJlYWN0IGZyb20gJ0B2aXRlanMvcGx1Z2luLXJlYWN0J1xuaW1wb3J0IHBhdGggZnJvbSAnbm9kZTpwYXRoJ1xuXG5jb25zdCBiYWNrZW5kSG9zdCA9IHByb2Nlc3MuZW52LkJBQ0tFTkRfSE9TVCB8fCAnMTI3LjAuMC4xJ1xuY29uc3QgcHJveHlIb3N0ID0gWycwLjAuMC4wJywgJzo6J10uaW5jbHVkZXMoYmFja2VuZEhvc3QpID8gJzEyNy4wLjAuMScgOiBiYWNrZW5kSG9zdFxuY29uc3QgYmFja2VuZFBvcnQgPSBwcm9jZXNzLmVudi5CQUNLRU5EX1BPUlQgfHwgJzMwMTgnXG5jb25zdCBiYWNrZW5kVGFyZ2V0ID0gYGh0dHA6Ly8ke3Byb3h5SG9zdH06JHtiYWNrZW5kUG9ydH1gXG5cbmV4cG9ydCBkZWZhdWx0IGRlZmluZUNvbmZpZyh7XG4gIHBsdWdpbnM6IFtyZWFjdCgpXSxcbiAgZXhwZXJpbWVudGFsOiB7XG4gICAgLy8gXHU1NDBFXHU3QUVGXHU1QzA2XHU4RDQ0XHU2RTkwXHU2MzAyXHU1MjMwXHU1RTI2XHU3MjQ4XHU2NzJDXHU3Njg0XHU4REVGXHU1Rjg0XHVGRjFCXHU1MjA2XHU1NzU3XHU5ODg0XHU1MkEwXHU4RjdEXHU1NDhDIENTUyBcdTVCNTdcdTRGNTNcdTRFNUZcdTk4N0JcdThEREZcdTk2OEZcdThCRTVcdThERUZcdTVGODRcdTMwMDJcbiAgICByZW5kZXJCdWlsdFVybChfZmlsZW5hbWUsIHsgaG9zdFR5cGUgfSkge1xuICAgICAgaWYgKGhvc3RUeXBlICE9PSAnaHRtbCcpIHJldHVybiB7IHJlbGF0aXZlOiB0cnVlIH1cbiAgICB9LFxuICB9LFxuICByZXNvbHZlOiB7XG4gICAgYWxpYXM6IHtcbiAgICAgICdAJzogcGF0aC5yZXNvbHZlKF9fZGlybmFtZSwgJy4vc3JjJyksXG4gICAgfSxcbiAgfSxcbiAgc2VydmVyOiB7XG4gICAgaG9zdDogJzAuMC4wLjAnLCAgIC8vIGRldi5zaCAvIGRldi5wczEgXHU0RjFBXHU3NTI4IENMSSAtLWhvc3QgXHU4OTg2XHU3NkQ2XG4gICAgcG9ydDogMzAxMSxcbiAgICBwcm94eToge1xuICAgICAgLy8gZGV2IFx1NjVGNiAvYXBpIFx1OEY2Q1x1NTNEMVx1NTIzMFx1NEUwRVx1NTQyRlx1NTJBOFx1ODExQVx1NjcyQ1x1NzZGOFx1NTQwQ1x1NzY4NCBGYXN0QVBJIFx1NTczMFx1NTc0MFxuICAgICAgJy9hcGknOiB7XG4gICAgICAgIHRhcmdldDogYmFja2VuZFRhcmdldCxcbiAgICAgICAgLy8gU1NFIFx1N0FFRlx1NzBCOVx1OTcwMFx1ODk4MVx1Nzk4MVx1NzUyOFx1N0YxM1x1NTFCMlxuICAgICAgICBjb25maWd1cmU6IChwcm94eSkgPT4ge1xuICAgICAgICAgIHByb3h5Lm9uKCdwcm94eVJlcScsIChfcHJveHlSZXEsIHJlcSkgPT4ge1xuICAgICAgICAgICAgaWYgKHJlcS51cmw/LmluY2x1ZGVzKCcvc3RyZWFtJykpIHtcbiAgICAgICAgICAgICAgX3Byb3h5UmVxLnNldEhlYWRlcignQWNjZXB0JywgJ3RleHQvZXZlbnQtc3RyZWFtJylcbiAgICAgICAgICAgICAgX3Byb3h5UmVxLnNldEhlYWRlcignQ2FjaGUtQ29udHJvbCcsICduby1jYWNoZScpXG4gICAgICAgICAgICAgIF9wcm94eVJlcS5zZXRIZWFkZXIoJ0Nvbm5lY3Rpb24nLCAna2VlcC1hbGl2ZScpXG4gICAgICAgICAgICB9XG4gICAgICAgICAgfSlcbiAgICAgICAgfSxcbiAgICAgIH0sXG4gICAgICAnL2hlYWx0aCc6IGJhY2tlbmRUYXJnZXQsXG4gICAgfSxcbiAgfSxcbiAgYnVpbGQ6IHtcbiAgICBvdXREaXI6ICdkaXN0JyxcbiAgICBzb3VyY2VtYXA6IGZhbHNlLFxuICAgIHJvbGx1cE9wdGlvbnM6IHtcbiAgICAgIG91dHB1dDoge1xuICAgICAgICAvLyBcdTYyOEFcdTkxQ0RcdTU3OEJcdTU2RkVcdTg4NjhcdTVFOTNcdTYyQzZcdTUyMzBcdTcyRUNcdTdBQ0IgY2h1bmssIFx1OTA3Rlx1NTE0RFx1NjI1M1x1OEZEQlx1NEUzQlx1NTMwNSArIFx1OEJBOVx1OTg3NVx1OTc2Mlx1NjMwOVx1OTcwMFx1NTJBMFx1OEY3RFx1MzAwMlxuICAgICAgICAvLyBcdTc1MjhcdTUxRkRcdTY1NzBcdTVGNjJcdTVGMEZcdTYzMDkgbm9kZV9tb2R1bGVzIFx1OERFRlx1NUY4NFx1NTMzOVx1OTE0RCwgXHU2QkQ0XHU1QkY5XHU4QzYxXHU1RjYyXHU1RjBGXHU2NkY0XHU1M0VGXHU5NzYwXHUzMDAyXG4gICAgICAgIG1hbnVhbENodW5rcyhpZCkge1xuICAgICAgICAgIGlmIChpZC5pbmNsdWRlcygnbm9kZV9tb2R1bGVzJykpIHtcbiAgICAgICAgICAgIGlmIChpZC5pbmNsdWRlcygnZWNoYXJ0cycpKSByZXR1cm4gJ2VjaGFydHMnXG4gICAgICAgICAgICBpZiAoaWQuaW5jbHVkZXMoJ2xpZ2h0d2VpZ2h0LWNoYXJ0cycpKSByZXR1cm4gJ2xpZ2h0d2VpZ2h0LWNoYXJ0cydcbiAgICAgICAgICB9XG4gICAgICAgIH0sXG4gICAgICB9LFxuICAgIH0sXG4gIH0sXG59KVxuIl0sCiAgIm1hcHBpbmdzIjogIjtBQUErVyxTQUFTLG9CQUFvQjtBQUM1WSxPQUFPLFdBQVc7QUFDbEIsT0FBTyxVQUFVO0FBRmpCLElBQU0sbUNBQW1DO0FBSXpDLElBQU0sY0FBYyxRQUFRLElBQUksZ0JBQWdCO0FBQ2hELElBQU0sWUFBWSxDQUFDLFdBQVcsSUFBSSxFQUFFLFNBQVMsV0FBVyxJQUFJLGNBQWM7QUFDMUUsSUFBTSxjQUFjLFFBQVEsSUFBSSxnQkFBZ0I7QUFDaEQsSUFBTSxnQkFBZ0IsVUFBVSxTQUFTLElBQUksV0FBVztBQUV4RCxJQUFPLHNCQUFRLGFBQWE7QUFBQSxFQUMxQixTQUFTLENBQUMsTUFBTSxDQUFDO0FBQUEsRUFDakIsY0FBYztBQUFBO0FBQUEsSUFFWixlQUFlLFdBQVcsRUFBRSxTQUFTLEdBQUc7QUFDdEMsVUFBSSxhQUFhLE9BQVEsUUFBTyxFQUFFLFVBQVUsS0FBSztBQUFBLElBQ25EO0FBQUEsRUFDRjtBQUFBLEVBQ0EsU0FBUztBQUFBLElBQ1AsT0FBTztBQUFBLE1BQ0wsS0FBSyxLQUFLLFFBQVEsa0NBQVcsT0FBTztBQUFBLElBQ3RDO0FBQUEsRUFDRjtBQUFBLEVBQ0EsUUFBUTtBQUFBLElBQ04sTUFBTTtBQUFBO0FBQUEsSUFDTixNQUFNO0FBQUEsSUFDTixPQUFPO0FBQUE7QUFBQSxNQUVMLFFBQVE7QUFBQSxRQUNOLFFBQVE7QUFBQTtBQUFBLFFBRVIsV0FBVyxDQUFDLFVBQVU7QUFDcEIsZ0JBQU0sR0FBRyxZQUFZLENBQUMsV0FBVyxRQUFRO0FBQ3ZDLGdCQUFJLElBQUksS0FBSyxTQUFTLFNBQVMsR0FBRztBQUNoQyx3QkFBVSxVQUFVLFVBQVUsbUJBQW1CO0FBQ2pELHdCQUFVLFVBQVUsaUJBQWlCLFVBQVU7QUFDL0Msd0JBQVUsVUFBVSxjQUFjLFlBQVk7QUFBQSxZQUNoRDtBQUFBLFVBQ0YsQ0FBQztBQUFBLFFBQ0g7QUFBQSxNQUNGO0FBQUEsTUFDQSxXQUFXO0FBQUEsSUFDYjtBQUFBLEVBQ0Y7QUFBQSxFQUNBLE9BQU87QUFBQSxJQUNMLFFBQVE7QUFBQSxJQUNSLFdBQVc7QUFBQSxJQUNYLGVBQWU7QUFBQSxNQUNiLFFBQVE7QUFBQTtBQUFBO0FBQUEsUUFHTixhQUFhLElBQUk7QUFDZixjQUFJLEdBQUcsU0FBUyxjQUFjLEdBQUc7QUFDL0IsZ0JBQUksR0FBRyxTQUFTLFNBQVMsRUFBRyxRQUFPO0FBQ25DLGdCQUFJLEdBQUcsU0FBUyxvQkFBb0IsRUFBRyxRQUFPO0FBQUEsVUFDaEQ7QUFBQSxRQUNGO0FBQUEsTUFDRjtBQUFBLElBQ0Y7QUFBQSxFQUNGO0FBQ0YsQ0FBQzsiLAogICJuYW1lcyI6IFtdCn0K
