#!/bin/bash
# -----------------------------------------------------------------------------
# Script: daily_cleanup.sh
# Purpose: Perform automated cleanup of SparkApplications, pods, jobs, and
#          enforce pending pod threshold in AKS namespaces.
# Schedule: Recommended to run every 2 hours via cron.
# -----------------------------------------------------------------------------

# Ensure kubectl is available in cron environment
export PATH=$PATH:/usr/local/bin

# Timestamp for logs
echo "===== Cleanup started at $(date '+%Y-%m-%d %H:%M:%S') ====="

# Function to convert age string (e.g., 6h47m, 3h, 47m, 2d) to total minutes
convert_age_to_minutes() {
    local age_str="$1"
    local total_min=0

    if [[ "$age_str" =~ ([0-9]+)d ]]; then
        total_min=$((total_min + ${BASH_REMATCH[1]} * 1440))
    fi
    if [[ "$age_str" =~ ([0-9]+)h ]]; then
        total_min=$((total_min + ${BASH_REMATCH[1]} * 60))
    fi
    if [[ "$age_str" =~ ([0-9]+)m ]]; then
        total_min=$((total_min + ${BASH_REMATCH[1]}))
    fi

    echo "$total_min"
}

# -----------------------------------------------------------------------------
# 1. Clean up SparkApplications older than 60 minutes with terminal states
# -----------------------------------------------------------------------------
echo "############ Cleaning SparkApplications ############"
kubectl get sparkapplication -n spark-operator --no-headers | while read -r line; do
    name=$(echo "$line" | awk '{print $1}')
    age=$(echo "$line" | awk '{print $2}')
    age_min=$(convert_age_to_minutes "$age")
    status=$(kubectl get sparkapplication "$name" -n spark-operator -o jsonpath='{.status.applicationState.state}' 2>/dev/null)

    if [[ "$age_min" -gt 60 ]]; then
        if [[ "$status" == "COMPLETED" || "$status" == "FAILED" || "$status" == "PENDING" || "$status" == "PENDING_RERUN" ]]; then
            echo "Deleting SparkApplication: $name (age=${age}, status=${status})"
            kubectl delete sparkapplication "$name" -n spark-operator
        else
            echo "Skipping $name (status=$status)"
        fi
    fi
done

# -----------------------------------------------------------------------------
# 2. Clean up Spark-Operator pods older than 60 minutes and not Running
# -----------------------------------------------------------------------------
echo "############ Cleaning Spark-Operator Pods ############"
kubectl get pods -n spark-operator --no-headers | while read -r line; do
    name=$(echo "$line" | awk '{print $1}')
    status=$(echo "$line" | awk '{print $3}')
    age=$(echo "$line" | awk '{print $5}')
    age_min=$(convert_age_to_minutes "$age")

    if [[ "$status" != "Running" && "$age_min" -gt 60 ]]; then
        echo "Deleting Spark-Operator Pod: $name (status=$status, age=${age_min}m)"
        kubectl delete pod "$name" -n spark-operator
    fi
done

# -----------------------------------------------------------------------------
# 3. Clean up Mosaic-Services pods older than 240 minutes in terminal states
# -----------------------------------------------------------------------------
echo "############ Cleaning Mosaic-Services Pods ############"
kubectl get pods -n mosaic-services --no-headers | while read -r line; do
    name=$(echo "$line" | awk '{print $1}')
    status=$(echo "$line" | awk '{print $3}')
    age=$(echo "$line" | awk '{print $5}')
    age_min=$(convert_age_to_minutes "$age")

    if [[ "$status" =~ ^(Completed|Error|OOMKilled|Evicted)$ && "$age_min" -gt 240 ]]; then
        echo "Deleting Mosaic Pod: $name (status=$status, age=${age_min}m)"
        kubectl delete pod "$name" -n mosaic-services
    fi
done

# -----------------------------------------------------------------------------
# 4. Clean up Mosaic-Services jobs older than 240 minutes and completed
# -----------------------------------------------------------------------------
echo "############ Cleaning Mosaic-Services Jobs ############"
kubectl get jobs -n mosaic-services --no-headers | while read -r line; do
    name=$(echo "$line" | awk '{print $1}')
    status=$(echo "$line" | awk '{print $2}')
    age=$(echo "$line" | awk '{print $5}')
    age_min=$(convert_age_to_minutes "$age")

    if [[ "$status" == "Complete" && "$age_min" -gt 240 ]]; then
        echo "Deleting Mosaic Job: $name (status=$status, age=${age_min}m)"
        kubectl delete job "$name" -n mosaic-services
    fi
done

# 5. Pending Pod Threshold Enforcement
echo "### Checking Pending Pods in Spark-Operator ###"
pending_count=$(kubectl get pods -n spark-operator | grep Pending | wc -l)
echo "Pending pods in spark-operator: $pending_count"

if [[ $pending_count -gt 50 ]]; then
    echo "Threshold exceeded. Deleting non-running pods..."
    kubectl get pods -n spark-operator | grep -Ei 'Completed|Error|OOMKilled|driver|Pending' | grep -vE 'Running|uki' | awk '{print $1}' | xargs -r kubectl delete pod -n spark-operator
else
    echo "Pending pod count is within threshold. No action needed."
fi

echo "===== Cleanup completed at $(date '+%Y-%m-%d %H:%M:%S') ====="
