(ns metabase.operations.connectors
  "Local connector store and live probes for the Data Admin connections panel.

  Saved MCP and REST connectors live in `resources/nubrix/connectors.edn` so the
  panel works without a new Liquibase migration and without writing to the
  Railway source tables. Secrets are redacted on every public response."
  (:require
   [cheshire.core :as json]
   [clojure.edn :as edn]
   [clojure.java.io :as io]
   [clojure.string :as str]
   [metabase.agent-api.settings :as agent-api.settings]
   [metabase.mcp.core :as mcp.core]
   [metabase.system.core :as system]
   [metabase.util.log :as log])
  (:import
   (java.net URI)
   (java.net.http HttpClient HttpRequest HttpRequest$BodyPublishers HttpResponse$BodyHandlers)
   (java.time Duration)))

(set! *warn-on-reflection* true)

(defn- repo-root
  "Directory that contains deps.edn, walking up from the working directory."
  []
  (loop [dir (io/file (System/getProperty "user.dir"))]
    (cond
      (nil? dir) (io/file (System/getProperty "user.dir"))
      (.exists (io/file dir "deps.edn")) dir
      :else (recur (.getParentFile dir)))))

(defn- store-file
  []
  (io/file (repo-root) "resources/nubrix/connectors.edn"))

(defonce ^{:private false} store (atom nil))

(defn- now-iso []
  (str (java.time.Instant/now)))

(defn- blank?
  [s]
  (or (nil? s) (and (string? s) (str/blank? s))))

(defn- http-url?
  "Accept only absolute http(s) URLs with a host and no userinfo."
  [s]
  (and (string? s)
       (try
         (let [uri (URI. s)]
           (and (#{"http" "https"} (.getScheme uri))
                (not (blank? (.getHost uri)))
                (nil? (.getUserInfo uri))
                (not (str/includes? s "@"))))
         (catch Exception _ false))))

(defn- load-store!
  []
  (let [file (store-file)]
    (if (.exists file)
      (try
        (edn/read-string (slurp file))
        (catch Exception e
          (log/warn e "Unable to read connector store; starting empty")
          {:mcp [] :rest []}))
      {:mcp [] :rest []})))

(defn- ensure-store!
  []
  (or @store (reset! store (load-store!))))

(defn- persist!
  [state]
  (let [file (store-file)]
    (io/make-parents file)
    (spit file (pr-str state)))
  state)

(defn- mutate!
  [f]
  (let [next-state (swap! store (fn [current]
                                  (f (or current (load-store!)))))]
    (persist! next-state)))

(defn- redact
  "Drop every stored secret. Callers only learn whether one is present."
  [connector]
  (cond-> (dissoc connector :token :api_key :password :authorization)
    (not (blank? (:token connector))) (assoc :has_token true)
    (not (blank? (:api_key connector))) (assoc :has_api_key true)))

(defn- find-connector
  [kind id]
  (first (filter #(= id (:id %)) (get (ensure-store!) kind))))

(defn- upsert
  [kind connector]
  (mutate! (fn [state]
             (let [rows (vec (or (get state kind) []))
                   without (vec (remove #(= (:id connector) (:id %)) rows))]
               (assoc state kind (conj without connector))))))

(defn- delete!
  [kind id]
  (mutate! (fn [state]
             (update state kind (fn [rows] (vec (remove #(= id (:id %)) rows)))))))

(defn- slug
  [prefix name]
  (let [base (-> (str (or name "connector"))
                 (str/lower-case)
                 (str/replace #"[^a-z0-9]+" "-")
                 (str/replace #"^-+|-+$" ""))]
    (str prefix "-" (if (blank? base) "connector" base) "-" (subs (str (random-uuid)) 0 8))))

(defn- site-base
  []
  (let [url (try (system/site-url) (catch Exception _ nil))]
    (when-not (blank? url)
      (str/replace url #"/+$" ""))))

(defn- absolute
  [path]
  (if-let [base (site-base)]
    (str base path)
    path))

(defn harness
  "This instance's own MCP server and Agent API, which the agentic harness connects to.
  MCP enabled already implies AI features are on, so the panel does not read the LLM settings namespace."
  []
  (let [mcp? (try (mcp.core/mcp-enabled?) (catch Exception _ false))
        agent? (try (agent-api.settings/agent-api-enabled?) (catch Exception _ false))
        mcp-path (try (mcp.core/mcp-canonical-path) (catch Exception _ "/api/metabase-mcp"))
        mcp-aliases (try (mcp.core/mcp-endpoint-paths) (catch Exception _ #{"/api/metabase-mcp" "/api/mcp"}))]
    {:ai_features_enabled (boolean (or mcp? agent?))
     :mcp {:id "harness-mcp"
           :name "NubrixAI MCP server"
           :kind "harness"
           :transport "streamable_http"
           :enabled (boolean mcp?)
           :status (if mcp? "available" "disabled")
           :url (absolute mcp-path)
           :aliases (mapv absolute (sort mcp-aliases))
           :auth "session_or_oauth"
           :summary "Streamable HTTP MCP endpoint for Cursor, Claude, VS Code and the in-repo agent harness. Tools follow the caller's Metabase permissions."
           :tools ["tools/list" "tools/call" "resources/list" "resources/read"]}
     :agent_api {:id "harness-agent-api"
                 :name "NubrixAI Agent API"
                 :kind "harness"
                 :enabled (boolean agent?)
                 :status (if agent? "available" "disabled")
                 :base_url (absolute "/api/agent")
                 :ping_url (absolute "/api/agent/v1/ping")
                 :auth "session_or_jwt"
                 :summary "Headless Agent API used by the agentic harness: search, construct, execute, and write content."
                 :endpoints [{:method "GET" :path "/api/agent/v1/ping" :summary "Health check"}
                             {:method "POST" :path "/api/agent/v1/search" :summary "Search tables, questions, dashboards"}
                             {:method "POST" :path "/api/agent/v2/construct-query" :summary "Build a query from a prompt"}
                             {:method "POST" :path "/api/agent/v2/query" :summary "Run a constructed query"}
                             {:method "POST" :path "/api/agent/v1/execute-sql" :summary "Run a native query when permitted"}]}}))

(defn- http-client
  []
  (-> (HttpClient/newBuilder)
      (.connectTimeout (Duration/ofSeconds 5))
      (.followRedirects java.net.http.HttpClient$Redirect/NORMAL)
      (.build)))

(defn- http-exchange
  [{:keys [method url headers body]}]
  (let [builder (-> (HttpRequest/newBuilder)
                    (.uri (URI. url))
                    (.timeout (Duration/ofSeconds 8)))]
    (doseq [[k v] headers]
      (.header builder (str k) (str v)))
    (.method builder
             (str/upper-case (name (or method :get)))
             (if body
               (HttpRequest$BodyPublishers/ofString body)
               (HttpRequest$BodyPublishers/noBody)))
    (let [response (.send (http-client) (.build builder) (HttpResponse$BodyHandlers/ofString))
          status (.statusCode response)
          raw (str (.body response))
          snippet (subs raw 0 (min 400 (count raw)))]
      {:status status
       :ok (<= 200 status 299)
       :body_snippet snippet})))

(defn- probe-mcp*
  [{:keys [url token]}]
  (when-not (http-url? url)
    (throw (ex-info "MCP URL must be an http(s) URL." {:status-code 400})))
  (let [headers (cond-> {"Accept" "application/json, text/event-stream"
                         "Content-Type" "application/json"}
                  (not (blank? token)) (assoc "Authorization" (str "Bearer " token)))
        body (json/generate-string {:jsonrpc "2.0" :id 1 :method "initialize"
                                    :params {:protocolVersion "2025-03-26"
                                             :capabilities {}
                                             :clientInfo {:name "nubrix-data-admin" :version "1"}}})
        response (try
                   (http-exchange {:method :post :url url :headers headers :body body})
                   (catch Exception e
                     {:ok false
                      :status 0
                      :error (.getMessage e)}))]
    (assoc response
           :reachable (or (:ok response)
                          (contains? #{401 403 405 406} (:status response)))
           :probed_at (now-iso))))

(defn- probe-rest*
  [{:keys [url method auth api_key]}]
  (when-not (http-url? url)
    (throw (ex-info "REST URL must be an http(s) URL." {:status-code 400})))
  (let [verb (if (= "POST" (some-> method str/upper-case)) :post :get)
        headers (case (some-> auth str)
                  "bearer" (when-not (blank? api_key) {"Authorization" (str "Bearer " api_key)})
                  "api_key_header" (when-not (blank? api_key) {"X-API-Key" api_key})
                  "basic" (when-not (blank? api_key) {"Authorization" (str "Basic " api_key)})
                  nil)
        response (try
                   (http-exchange {:method verb :url url :headers (or headers {})})
                   (catch Exception e
                     {:ok false :status 0 :error (.getMessage e)}))]
    (assoc response
           :reachable (or (:ok response) (contains? #{401 403 405} (:status response)))
           :probed_at (now-iso))))

(defn- status-from-probe
  [enabled probe]
  (cond
    (not enabled) "disabled"
    (:ok probe) "connected"
    (:reachable probe) "available"
    :else "error"))

(def enterprise-mcp-catalog
  "Enterprise tools discussed for the Sanjeev architecture call.
  These are MCP-native where a vendor server exists. URL stays blank until an admin pastes the customer endpoint."
  [{:id "ent-salesforce" :name "Salesforce" :category "CRM" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "CRM accounts, opportunities and cases. Replaces the Celigo slot for Salesforce."
    :tools ["salesforce.search" "salesforce.get_record"]}
   {:id "ent-dynamics" :name "Microsoft Dynamics" :category "ERP" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "Dynamics 365 finance and supply-chain entities."
    :tools ["dynamics.list_entities" "dynamics.get_entity"]}
   {:id "ent-netsuite" :name "Oracle NetSuite" :category "ERP" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "NetSuite orders, items and inventory."
    :tools ["netsuite.search" "netsuite.get_record"]}
   {:id "ent-sap" :name "SAP" :category "ERP" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "SAP business documents exposed through an MCP server."
    :tools ["sap.query"]}
   {:id "ent-shopify" :name "Shopify" :category "Commerce" :transport "streamable_http"
    :auth "bearer" :status "template" :enabled false
    :summary "Orders and inventory from a Shopify store."
    :tools ["shopify.list_orders" "shopify.list_products"]}
   {:id "ent-amazon" :name "Amazon" :category "Commerce" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "Seller and marketplace orders."
    :tools ["amazon.list_orders"]}
   {:id "ent-walmart" :name "Walmart" :category "Commerce" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "Walmart marketplace orders and items."
    :tools ["walmart.list_orders"]}
   {:id "ent-snowflake" :name "Snowflake" :category "Warehouse" :transport "streamable_http"
    :auth "bearer" :status "template" :enabled false
    :summary "Warehouse queries through a Snowflake MCP server."
    :tools ["snowflake.list_tables" "snowflake.query"]}
   {:id "ent-acumatica" :name "Acumatica" :category "ERP" :transport "streamable_http"
    :auth "oauth2" :status "template" :enabled false
    :summary "Acumatica ERP contracts and inventory."
    :tools ["acumatica.get_entity"]}])

(defn- harness-client-config
  "JSON an agentic client (Cursor, Claude, the in-repo harness) can load.
  Only enabled connectors that already have an http(s) URL are included.
  Secrets stay in the store; this document is URLs only."
  []
  (let [info (harness)
        saved (->> (:mcp (ensure-store!))
                   (filter #(and (:enabled % true) (http-url? (:url %))))
                   (mapv (fn [{:keys [id url]}]
                           [id {:url url}])))]
    {:mcpServers (into {(get-in info [:mcp :id]) {:url (get-in info [:mcp :url])}}
                       saved)}))

(defn public-catalog
  []
  (let [state (ensure-store!)]
    {:mcp_servers (mapv redact (:mcp state))
     :rest_apis (mapv redact (:rest state))
     :agent_harness (harness)
     :harness_config (harness-client-config)}))

(defn save-mcp!
  [{:keys [id name url token category summary tools enabled]}]
  (when (blank? name)
    (throw (ex-info "Connector name is required." {:status-code 400})))
  (when-not (http-url? url)
    (throw (ex-info "MCP URL must be an http(s) URL." {:status-code 400})))
  (let [existing (when id (find-connector :mcp id))
        token* (if (blank? token) (:token existing) token)
        row {:id (or id (slug "mcp" name))
             :name name
             :url url
             :category (or category "Custom")
             :transport "streamable_http"
             :auth (if (blank? token*) "none" "bearer")
             :token token*
             :summary (or summary "")
             :tools (vec (or tools []))
             :enabled (if (nil? enabled) true (boolean enabled))
             :status "saved"
             :updated_at (now-iso)}]
    (upsert :mcp row)
    {:connector (redact row)}))

(defn save-rest!
  [{:keys [id name url method auth api_key category summary sample_path enabled]}]
  (when (blank? name)
    (throw (ex-info "Connector name is required." {:status-code 400})))
  (when-not (http-url? url)
    (throw (ex-info "REST URL must be an http(s) URL." {:status-code 400})))
  (let [existing (when id (find-connector :rest id))
        key* (if (blank? api_key) (:api_key existing) api_key)
        auth* (or auth "none")
        row {:id (or id (slug "rest" name))
             :name name
             :url url
             :method (if (= "POST" (some-> method str/upper-case)) "POST" "GET")
             :auth auth*
             :api_key key*
             :category (or category "Custom")
             :summary (or summary "")
             :sample_path (or sample_path "")
             :enabled (if (nil? enabled) true (boolean enabled))
             :status "saved"
             :updated_at (now-iso)}]
    (upsert :rest row)
    {:connector (redact row)}))

(defn remove-connector!
  [kind id]
  (when-not (#{:mcp :rest} kind)
    (throw (ex-info "Unknown connector kind." {:status-code 400})))
  (when-not (find-connector kind id)
    (throw (ex-info "Connector not found." {:status-code 404})))
  (delete! kind id)
  {:ok true :id id})

(defn test-mcp!
  [payload]
  (let [id (:id payload)
        saved (when id (find-connector :mcp id))
        spec {:url (or (:url payload) (:url saved))
              :token (if (blank? (:token payload)) (:token saved) (:token payload))}
        probe (probe-mcp* spec)]
    (when saved
      (upsert :mcp (assoc saved
                          :status (status-from-probe (:enabled saved true) probe)
                          :last_probe probe
                          :updated_at (now-iso))))
    {:probe probe}))

(defn test-rest!
  [payload]
  (let [id (:id payload)
        saved (when id (find-connector :rest id))
        spec {:url (or (:url payload) (:url saved))
              :method (or (:method payload) (:method saved) "GET")
              :auth (or (:auth payload) (:auth saved) "none")
              :api_key (if (blank? (:api_key payload)) (:api_key saved) (:api_key payload))}
        probe (probe-rest* spec)]
    (when saved
      (upsert :rest (assoc saved
                           :status (status-from-probe (:enabled saved true) probe)
                           :last_probe probe
                           :updated_at (now-iso))))
    {:probe probe}))

(defn test-harness!
  "Probe the local Agent API ping when site-url points at a reachable server.
  MCP itself needs an MCP session, so we report its configured path without a JSON-RPC call."
  []
  (let [info (harness)
        ping (get-in info [:agent_api :ping_url])]
    {:agent_harness info
     :agent_api_probe (if (http-url? ping)
                        (try
                          (probe-rest* {:url ping :method "GET" :auth "none"})
                          (catch Exception e
                            {:ok false :reachable false :error (.getMessage e)}))
                        {:ok false
                         :reachable false
                         :skipped true
                         :message "Set a site URL to probe the Agent API from this server."})}))
