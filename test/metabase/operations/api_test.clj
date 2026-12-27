(ns metabase.operations.api-test
  (:require
   [clojure.java.io :as io]
   [clojure.test :refer [deftest is testing]]
   [metabase.operations.api :as operations.api]
   [metabase.operations.connectors :as connectors]))

(defn- detect [payload]
  (#'operations.api/detect-schema payload))

(deftest detect-schema-infers-postgres-types-test
  (testing "scalar JSON values map to typed PostgreSQL columns"
    (let [result (detect [{"orderId"   "SO-1042"
                           "amount"    12450.50
                           "qty"       40
                           "priority"  true
                           "orderedOn" "2026-12-18"
                           "shippedAt" "2026-12-18T09:30:00Z"}])
          by-path (into {} (map (juxt :source_path identity)) (:columns result))]
      (is (= 1 (:object_count result)))
      (is (= "text" (:type (get by-path "orderId"))))
      (is (= "double precision" (:type (get by-path "amount"))))
      (is (= "bigint" (:type (get by-path "qty"))))
      (is (= "boolean" (:type (get by-path "priority"))))
      (is (= "date" (:type (get by-path "orderedOn"))))
      (is (= "timestamptz" (:type (get by-path "shippedAt"))))
      (is (= "order_id" (:column (get by-path "orderId")))))))

(deftest detect-schema-flattens-nested-objects-test
  (let [result (detect [{"orderId"  "SO-1"
                         "customer" {"name" "Pine Brewery" "region" "North"}
                         "lines"    [{"sku" "KEG-50" "qty" 40}]}])
        by-path (into {} (map (juxt :source_path identity)) (:columns result))]
    (is (= "customer_name" (:column (get by-path "customer.name"))))
    (is (= "text" (:type (get by-path "customer.name"))))
    (is (= "customer_region" (:column (get by-path "customer.region"))))
    (is (= "jsonb" (:type (get by-path "lines"))))
    (is (re-find #"CREATE TABLE detected_payload" (:ddl result)))))

(deftest detect-schema-marks-nullable-and-rejects-non-objects-test
  (let [result (detect [{"id" 1 "note" nil} {"id" 2}])
        by-path (into {} (map (juxt :source_path identity)) (:columns result))]
    (is (true? (:nullable (get by-path "note"))))
    (is (false? (:nullable (get by-path "id")))))
  (is (thrown? clojure.lang.ExceptionInfo (detect [])))
  (is (thrown? clojure.lang.ExceptionInfo (detect "not-an-object"))))

(deftest connector-store-redacts-secrets-and-rejects-bad-urls-test
  (let [file (#'connectors/store-file)
        previous (when (.exists file) (slurp file))]
    (try
      (let [saved (connectors/save-mcp! {:name "Warehouse MCP"
                                         :url "https://mcp.example.test/mcp"
                                         :token "super-secret"
                                         :tools ["list_tables"]})
            id (get-in saved [:connector :id])
            catalog (connectors/public-catalog)]
        (is (string? id))
        (is (true? (get-in saved [:connector :has_token])))
        (is (nil? (get-in saved [:connector :token])))
        (is (some #(= id (:id %)) (:mcp_servers catalog)))
        (is (every? #(nil? (:token %)) (:mcp_servers catalog)))
        (connectors/remove-connector! :mcp id))
      (is (thrown-with-msg? clojure.lang.ExceptionInfo #"http\(s\)"
                            (connectors/save-rest! {:name "Bad" :url "file:///etc/passwd"})))
      (is (thrown-with-msg? clojure.lang.ExceptionInfo #"not found"
                            (connectors/remove-connector! :rest "missing-connector")))
      (finally
        (if previous
          (spit file previous)
          (when (.exists file) (.delete file)))
        (reset! connectors/store nil)))))

(deftest harness-exposes-local-mcp-and-agent-api-test
  (let [info (connectors/harness)]
    (is (contains? #{true false} (:ai_features_enabled info)))
    (is (re-find #"/api/metabase-mcp$" (get-in info [:mcp :url])))
    (is (re-find #"/api/agent$" (get-in info [:agent_api :base_url])))
    (is (seq (get-in info [:agent_api :endpoints])))))

(deftest rest-probe-refuses-non-http-urls-test
  (is (thrown-with-msg? clojure.lang.ExceptionInfo #"http\(s\)"
                        (connectors/test-rest! {:url "ftp://files.example/orders"}))))
