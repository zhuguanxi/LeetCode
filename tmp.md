---
platform: LeetCode
problem_id: 33
title: "Search in Rotated Sorted Array"
slug: "search-in-rotated-sorted-array"
difficulty: "Medium"

official_topics:
  - Array
  - Binary Search

personal_tags: []
solved_date: null
---

# 33. Search in Rotated Sorted Array

## 1. Problem Description

### Problem Link

[LeetCode](https://leetcode.com/problems/search-in-rotated-sorted-array/)

### Description

給定一個原本依照**嚴格遞增**排序、且元素互不相同的整數陣列 `nums`。陣列可能在某個未知位置旋轉過。請在 `nums` 中尋找 `target`：若找到，回傳它的索引；否則回傳 `-1`。

要求時間複雜度為 **O(log n)**。

### Examples

**Example 1**

```text
Input: nums = [4,5,6,7,0,1,2], target = 0
Output: 4
Explanation: nums[4] == 0
```

**Example 2**

```text
Input: nums = [4,5,6,7,0,1,2], target = 3
Output: -1
Explanation: 3 is not in nums.
```

**Example 3**

```text
Input: nums = [1], target = 0
Output: -1
```

### Constraints

- `1 <= nums.length <= 5000`
- `-10^4 <= nums[i] <= 10^4`
- `nums` 中的所有元素互不相同。
- `nums` 原本為遞增排序，並可能經過一次旋轉。
- `-10^4 <= target <= 10^4`

---

## 2. Key Insight

旋轉後的陣列整體不一定有序，但對任意一次二分搜尋切分出的區間 `[left, mid]` 和 `[mid, right]`，**至少有一側仍然保持遞增排序**。

先判斷哪一側有序，再檢查 `target` 是否落在該側的值域內，就能決定下一步保留哪一半，因此仍可維持 O(log n) 時間複雜度。

---

## 3. Approaches

### Approach 1: Modified Binary Search

**Core Idea**

每次計算 `mid` 後，判斷左半部是否有序：

- 若 `nums[left] <= nums[mid]`，代表左半部有序。再判斷 `target` 是否位於 `[nums[left], nums[mid])`。
- 否則右半部必定有序，再判斷 `target` 是否位於 `(nums[mid], nums[right]]`。

根據判斷結果，排除不可能包含 `target` 的一半區間。

**Algorithm**

1. 初始化 `left = 0`、`right = nums.size() - 1`。
2. 當 `left <= right` 時，計算中間索引 `mid = left + (right - left) / 2`。
3. 若 `nums[mid] == target`，直接回傳 `mid`。
4. 若 `nums[left] <= nums[mid]`，表示左半部有序：
   - 若 `nums[left] <= target < nums[mid]`，將搜尋範圍縮小到左半部，設定 `right = mid - 1`。
   - 否則搜尋右半部，設定 `left = mid + 1`。
5. 否則表示右半部有序：
   - 若 `nums[mid] < target <= nums[right]`，將搜尋範圍縮小到右半部，設定 `left = mid + 1`。
   - 否則搜尋左半部，設定 `right = mid - 1`。
6. 若搜尋區間耗盡仍未找到，回傳 `-1`。

**Complexity Analysis**

- Time Complexity: `O(log n)`，每次迭代都將搜尋區間縮小約一半。
- Space Complexity: `O(1)`，只使用固定數量的變數。

**Language:** C++

**Code**

```cpp
class Solution {
public:
    int search(vector<int>& nums, int target) {
        int left = 0;
        int right = static_cast<int>(nums.size()) - 1;

        while (left <= right) {
            int mid = left + (right - left) / 2;

            if (nums[mid] == target) {
                return mid;
            }

            // The left half is sorted.
            if (nums[left] <= nums[mid]) {
                if (nums[left] <= target && target < nums[mid]) {
                    right = mid - 1;
                } else {
                    left = mid + 1;
                }
            }
            // The right half is sorted.
            else {
                if (nums[mid] < target && target <= nums[right]) {
                    left = mid + 1;
                } else {
                    right = mid - 1;
                }
            }
        }

        return -1;
    }
};
```

**Trade-off**

- 優點：符合題目要求的 O(log n) 時間複雜度，且只需要 O(1) 額外空間。
- 限制：這個判斷方式利用了題目「元素互不相同」的條件；若允許重複元素，判斷哪一側有序時需要額外處理兩端與中點相等的情況。

---

## 4. Mistakes & Edge Cases

### Mistakes

<!-- 請在自己實際遇到錯誤時補充，不需要為了填滿欄位而編造。 -->

### Edge Cases

- 陣列只有一個元素。
- `target` 位於旋轉後陣列的第一個或最後一個位置。
- `target` 不存在於陣列中。
- 陣列沒有發生旋轉，例如 `[1, 2, 3, 4, 5]`。
- 搜尋範圍縮小到只剩一個元素時，仍須檢查該元素。
