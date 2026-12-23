(ns metabase.operations.api-test
  (:require
   [clojure.test :refer [deftest is testing]]
   [metabase.operations.api :as operations.api]))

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
