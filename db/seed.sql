-- Three starter problems for a fresh database. Safe to re-run.
BEGIN;

INSERT INTO problems (slug, title, description, difficulty, tags, constraints,
                      input_schema, code_templates, official_solution, execution_template)
SELECT 'sum-of-array', 'Sum of Array', 'Return the sum of all integers in `nums`.', 'easy', 'array',
       '1 <= nums.length <= 10000
-1000 <= nums[i] <= 1000',
       '[{"name": "nums", "type": "List[int]"}]'::jsonb,
       '{"python": "class Solution:\n    def sumArray(self, nums):\n        pass\n", "javascript": "class Solution {\n    sumArray(nums) {\n    }\n}\n", "java": "class Solution {\n    public int sumArray(int[] nums) {\n        return 0;\n    }\n}\n", "cpp": "class Solution {\npublic:\n    int sumArray(vector<int>& nums) {\n        return 0;\n    }\n};\n"}'::jsonb,
       'class Solution:
    def sumArray(self, nums):
        return sum(nums)
',
       '{"python": {}, "javascript": {}, "java": {"input_parsing": "java.util.Scanner in = new java.util.Scanner(System.in);\n        int[] nums = java.util.Arrays.stream(in.nextLine().replaceAll(\"[\\\\[\\\\]\\\\s]\", \"\").split(\",\")).mapToInt(Integer::parseInt).toArray();", "function_call": "s.sumArray(nums)"}, "cpp": {"input_parsing": "#include <bits/stdc++.h>\nusing namespace std;", "function_call": "int main() {\n    string line; getline(cin, line);\n    for (char& c : line) if (c == ''['' || c == '']'' || c == '','') c = '' '';\n    istringstream values(line); vector<int> nums; for (int v; values >> v;) nums.push_back(v);\n    cout << Solution().sumArray(nums);\n}"}}'::jsonb
WHERE NOT EXISTS (SELECT 1 FROM problems WHERE slug = 'sum-of-array');
INSERT INTO sample_testcases (problem_id, input_data, expected_output, explanation)
SELECT p.id, v.* FROM problems p, (VALUES
    ('[1,2,3,4]', '10', '1 + 2 + 3 + 4'),
    ('[-5,5]', '0', NULL)
) AS v (input_data, expected_output, explanation)
WHERE p.slug = 'sum-of-array'
  AND NOT EXISTS (SELECT 1 FROM sample_testcases t WHERE t.problem_id = p.id);
INSERT INTO hidden_testcases (problem_id, input_data, expected_output)
SELECT p.id, v.* FROM problems p, (VALUES
    ('[7]', '7'),
    ('[-1,-2,-3]', '-6'),
    ('[1000,1000,1000]', '3000')
) AS v (input_data, expected_output)
WHERE p.slug = 'sum-of-array'
  AND NOT EXISTS (SELECT 1 FROM hidden_testcases t WHERE t.problem_id = p.id);

INSERT INTO problems (slug, title, description, difficulty, tags, constraints,
                      input_schema, code_templates, official_solution, execution_template)
SELECT 'two-sum', 'Two Sum', 'Return the indices, smallest first, of the two numbers in `nums` that add up to `target`. Exactly one pair exists.', 'easy', 'array,hash-table',
       '2 <= nums.length <= 10000
Exactly one valid answer exists',
       '[{"name": "nums", "type": "List[int]"}, {"name": "target", "type": "int"}]'::jsonb,
       '{"python": "class Solution:\n    def twoSum(self, nums, target):\n        pass\n", "javascript": "class Solution {\n    twoSum(nums, target) {\n    }\n}\n", "java": "class Solution {\n    public int[] twoSum(int[] nums, int target) {\n        return new int[0];\n    }\n}\n", "cpp": "class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        return {};\n    }\n};\n"}'::jsonb,
       'class Solution:
    def twoSum(self, nums, target):
        seen = {}
        for i, n in enumerate(nums):
            if target - n in seen:
                return [seen[target - n], i]
            seen[n] = i
',
       '{"python": {}, "javascript": {}, "java": {"input_parsing": "java.util.Scanner in = new java.util.Scanner(System.in);\n        int[] nums = java.util.Arrays.stream(in.nextLine().replaceAll(\"[\\\\[\\\\]\\\\s]\", \"\").split(\",\")).mapToInt(Integer::parseInt).toArray();\n        int target = Integer.parseInt(in.nextLine().trim());", "function_call": "java.util.Arrays.toString(s.twoSum(nums, target))"}, "cpp": {"input_parsing": "#include <bits/stdc++.h>\nusing namespace std;", "function_call": "int main() {\n    string line; getline(cin, line);\n    for (char& c : line) if (c == ''['' || c == '']'' || c == '','') c = '' '';\n    istringstream values(line); vector<int> nums; for (int v; values >> v;) nums.push_back(v);\n    int target; cin >> target;\n    auto r = Solution().twoSum(nums, target);\n    cout << \"[\";\n    for (size_t i = 0; i < r.size(); i++) cout << (i ? \",\" : \"\") << r[i];\n    cout << \"]\";\n}"}}'::jsonb
WHERE NOT EXISTS (SELECT 1 FROM problems WHERE slug = 'two-sum');
INSERT INTO sample_testcases (problem_id, input_data, expected_output, explanation)
SELECT p.id, v.* FROM problems p, (VALUES
    ('[2,7,11,15]
9', '[0,1]', 'nums[0] + nums[1] = 9'),
    ('[3,2,4]
6', '[1,2]', NULL)
) AS v (input_data, expected_output, explanation)
WHERE p.slug = 'two-sum'
  AND NOT EXISTS (SELECT 1 FROM sample_testcases t WHERE t.problem_id = p.id);
INSERT INTO hidden_testcases (problem_id, input_data, expected_output)
SELECT p.id, v.* FROM problems p, (VALUES
    ('[3,3]
6', '[0,1]'),
    ('[-1,-2,-3,-4,-5]
-8', '[2,4]')
) AS v (input_data, expected_output)
WHERE p.slug = 'two-sum'
  AND NOT EXISTS (SELECT 1 FROM hidden_testcases t WHERE t.problem_id = p.id);

INSERT INTO problems (slug, title, description, difficulty, tags, constraints,
                      input_schema, code_templates, official_solution, execution_template)
SELECT 'reverse-string', 'Reverse a String', 'Return the string `s` with its characters in reverse order.', 'easy', 'string',
       '1 <= s.length <= 10000
s contains only lowercase letters',
       '[{"name": "s", "type": "str"}]'::jsonb,
       '{"python": "class Solution:\n    def reverse(self, s):\n        pass\n", "javascript": "class Solution {\n    reverse(s) {\n    }\n}\n", "java": "class Solution {\n    public String reverse(String s) {\n        return \"\";\n    }\n}\n", "cpp": "class Solution {\npublic:\n    string reverseString(string s) {\n        return \"\";\n    }\n};\n"}'::jsonb,
       'class Solution:
    def reverse(self, s):
        return s[::-1]
',
       '{"python": {}, "javascript": {}, "java": {"input_parsing": "java.util.Scanner in = new java.util.Scanner(System.in);\n        String text = in.nextLine().replace(\"\\\"\", \"\");", "function_call": "s.reverse(text)"}, "cpp": {"input_parsing": "#include <bits/stdc++.h>\nusing namespace std;", "function_call": "int main() {\n    string text; getline(cin, text);\n    text.erase(remove(text.begin(), text.end(), ''\"''), text.end());\n    cout << Solution().reverseString(text);\n}"}}'::jsonb
WHERE NOT EXISTS (SELECT 1 FROM problems WHERE slug = 'reverse-string');
INSERT INTO sample_testcases (problem_id, input_data, expected_output, explanation)
SELECT p.id, v.* FROM problems p, (VALUES
    ('"hello"', 'olleh', NULL),
    ('"ab"', 'ba', NULL)
) AS v (input_data, expected_output, explanation)
WHERE p.slug = 'reverse-string'
  AND NOT EXISTS (SELECT 1 FROM sample_testcases t WHERE t.problem_id = p.id);
INSERT INTO hidden_testcases (problem_id, input_data, expected_output)
SELECT p.id, v.* FROM problems p, (VALUES
    ('"a"', 'a'),
    ('"racecar"', 'racecar')
) AS v (input_data, expected_output)
WHERE p.slug = 'reverse-string'
  AND NOT EXISTS (SELECT 1 FROM hidden_testcases t WHERE t.problem_id = p.id);

COMMIT;
