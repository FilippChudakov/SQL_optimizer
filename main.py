import sqlite3
import time


def analyze_query(sql):
    problems = []
    sql_lower = sql.lower()
    
    if 'select' in sql_lower and '*' in sql and 'count(*)' not in sql_lower:
        problems.append("SELECT * - выбирает все столбцы, лучше указать конкретные")
    
    where_functions = ['upper()', 'lower()', 'year()', 'month()', 'day()', 'cast()', 'convert()']
    for func in where_functions:
        if f'where {func}' in sql_lower or f'and {func}' in sql_lower or f'or {func}' in sql_lower:
            problems.append(f"Функция {func} в WHERE блокирует использование индексов")
            break
        
    if 'like' in sql_lower:
        if 'like \'%' in sql_lower or 'like "%' in sql_lower:
            problems.append("LIKE с начальным % приводит к полному сканированию таблицы")
        
    select_index = sql_lower.find('select')
    if select_index >= 0:
        after_select = sql_lower[select_index + 6:]
        if after_select.find('(select') >= 0:
            problems.append("Подзапрос в SELECT выполняется для каждой строки (N+1 проблема)")
        
    if 'distinct' in sql_lower and ('join' in sql_lower or 'inner join' in sql_lower or 'left join' in sql_lower):
        problems.append("DISTINCT с JOIN часто маскирует проблему дублирования строк")
    
    if 'select' in sql_lower and 'limit' not in sql_lower:
        aggregate_funcs = ['count()', 'sum()', 'avg()', 'min()', 'max()', 'group by']
        has_aggregate = any(func in sql_lower for func in aggregate_funcs)
        if not has_aggregate:
            problems.append("Нет LIMIT - запрос может вернуть очень много строк")
        
    if ' where ' in sql_lower:
        where_part = sql_lower.split(' where ')[1]
        for keyword in [' group by ', ' order by ', ' limit ', ' having ']:
            if keyword in where_part:
                where_part = where_part.split(keyword)[0]
        
        or_count = where_part.count(' or ')
        if or_count > 2:
            problems.append(f"Много условий OR ({or_count}) может ухудшить производительность")
    
    select_count = sql_lower.count('select')
    if select_count > 3:
        problems.append(f"Много вложенных подзапросов ({select_count}) - можно упростить")
    
    if ' order by ' in sql_lower:
        order_by_index = sql_lower.find(' order by ')
        order_by_part = sql_lower[order_by_index + 10:]
        for keyword in [' limit ', ' having ', ' where ', ' group by ']:
            if keyword in order_by_part:
                order_by_part = order_by_part.split(keyword)[0]
        
        order_by_functions = ['upper()', 'lower()', 'substr()', 'substring()', 'trim()', 'ltrim()', 'rtrim()']
        for func in order_by_functions:
            if func in order_by_part:
                problems.append(f"ORDER BY с функцией {func} не использует индексы")
                break
    
    if ' join ' in sql_lower and ' on ' not in sql_lower:
        problems.append("JOIN без условия ON приведет к декартову произведению")
    
    return problems

    
def optimize_sql(sql):
    optimized = sql
    sql_lower = optimized.lower()

    if 'select *' in sql_lower:
        from_pos = sql_lower.find(' from ')

        if from_pos > 0:
            after_from = sql_lower[from_pos + 6:]
            table_end = len(after_from)

            for end_char in [' ', ',', ')', '\n', '\t', ' where ', ' join ', ' group ', ' order ', ' limit ']:
                pos = after_from.find(end_char)
                if pos > 0 and pos < table_end:
                    table_end = pos

            if table_end > 0:
                table_name = after_from[:table_end].strip()
                select_pos = sql_lower.find('select *')

                if select_pos >= 0:
                    optimized = optimized[:select_pos] + f'select {table_name}.id, ' + optimized[select_pos + 8:]

    pos = 0
    while True:
        year_pos = sql_lower.find('year(', pos)
        if year_pos == -1:
            break
        
        bracket_count = 1
        end_pos = year_pos + 5

        while bracket_count > 0 and end_pos < len(sql_lower):
            if sql_lower[end_pos] == '(':
                bracket_count += 1
            elif sql_lower[end_pos] == ')':
                bracket_count -= 1
            end_pos += 1

        arg_start = year_pos + 5
        arg_end = end_pos - 1
        column = sql_lower[arg_start:arg_end].strip()

        if end_pos < len(sql_lower):
            while end_pos < len(sql_lower) and sql_lower[end_pos] in ' \t\n':
                end_pos += 1

            if sql_lower[end_pos:end_pos+1] == '=':
                value_start = end_pos + 1

                while value_start < len(sql_lower) and sql_lower[value_start] in ' \t\n':
                    value_start += 1

                year = ''
                value_pos = value_start

                while value_pos < len(sql_lower) and sql_lower[value_pos].isdigit() and len(year) < 4:
                    year += sql_lower[value_pos]
                    value_pos += 1

                if len(year) == 4:
                    old_expr = optimized[year_pos:value_pos]
                    new_expr = f"{column} >= '{year}-01-01' AND {column} < '{int(year)+1}-01-01'"
                    optimized = optimized.replace(old_expr, new_expr, 1)

        pos = year_pos + 1

    functions_to_replace = [('upper(', 'lower()'), ('lower(', 'upper()')]

    for func_name, replace_type in functions_to_replace:
        pos = 0
        while True:
            func_pos = sql_lower.find(func_name, pos)
            if func_pos == -1:
                break

            bracket_count = 1
            end_pos = func_pos + len(func_name)

            while bracket_count > 0 and end_pos < len(sql_lower):
                if sql_lower[end_pos] == '(':
                    bracket_count += 1
                elif sql_lower[end_pos] == ')':
                    bracket_count -= 1
                end_pos += 1

            arg_start = func_pos + len(func_name)
            arg_end = end_pos - 1
            column = sql_lower[arg_start:arg_end].strip()

            if end_pos < len(sql_lower):
                check_pos = end_pos
                while check_pos < len(sql_lower) and sql_lower[check_pos] in ' \t\n':
                    check_pos += 1

                if sql_lower[check_pos:check_pos+1] == '=':
                    value_start = check_pos + 1
                    while value_start < len(sql_lower) and sql_lower[value_start] in ' \t\n':
                        value_start += 1

                    if value_start < len(sql_lower) and sql_lower[value_start] in ("'", '"'):
                        quote_char = sql_lower[value_start]
                        quote_end = value_start + 1

                        while quote_end < len(sql_lower) and sql_lower[quote_end] != quote_char:
                            quote_end += 1

                        if quote_end < len(sql_lower):
                            value = optimized[value_start + 1:quote_end]
                            old_expr = optimized[func_pos:quote_end + 1]

                            if replace_type == 'lower()':
                                new_value = value.lower()
                                new_expr = f"{column} = '{new_value}'"
                            else:
                                new_value = value.upper()
                                new_expr = f"{column} = '{new_value}'"

                            optimized = optimized.replace(old_expr, new_expr, 1)

            pos = func_pos + 1

    lines = optimized.split('\n')
    for line_idx, line in enumerate(lines):
        line_lower = line.lower()
        words = line.split()

        i = 0
        while i < len(words):
            if i + 2 < len(words) and words[i+1] == '=':
                column = words[i]
                values = []

                j = i
                while j < len(words):
                    if j + 2 < len(words) and words[j+1] == '=':
                        if words[j] == column:
                            values.append(words[j+2])

                            if j + 3 < len(words) and words[j+3].lower() == 'or':
                                j += 4
                            else:
                                break
                        else:
                            break
                    else:
                        break

                if len(values) >= 2:
                    old_parts = []
                    for k in range(len(values)):
                        old_parts.append(f"{column} = {values[k]}")
                        if k < len(values) - 1:
                            old_parts.append("OR")

                    old_expr = ' '.join(old_parts)
                    new_expr = f"{column} IN ({', '.join(values)})"

                    line = line.replace(old_expr, new_expr, 1)

                    i += 1
                else:
                    i += 1
            else:
                i += 1

        lines[line_idx] = line

    optimized = '\n'.join(lines)

    sql_lower = optimized.lower()
    if 'limit' not in sql_lower:
        aggregate_funcs = ['count(', 'sum(', 'avg(', 'min(', 'max(']
        has_aggregate = False
        for func in aggregate_funcs:
            if func in sql_lower:
                has_aggregate = True
                break
            
        if 'group by' in sql_lower:
            has_aggregate = True

        if not has_aggregate:
            optimized = optimized.rstrip()
            if optimized.endswith(';'):
                optimized = optimized[:-1] + ' LIMIT 100;'
            else:
                optimized += ' LIMIT 100'

    sql_lower = optimized.lower()
    if 'distinct' in sql_lower and 'group by' in sql_lower:
        distinct_pos = sql_lower.find('distinct')
        if distinct_pos >= 0:
            optimized = optimized[:distinct_pos] + optimized[distinct_pos + 8:]

    sql_lower = optimized.lower()
    pos = 0
    while True:
        join_pos = sql_lower.find(' join ', pos)
        if join_pos == -1:
            break
        
        before_join = sql_lower[max(0, join_pos - 10):join_pos].strip()
        join_types = ['inner', 'left', 'right', 'outer', 'cross']
        has_type = False
        for join_type in join_types:
            if before_join.endswith(join_type):
                has_type = True
                break
            
        if not has_type:
            optimized = optimized[:join_pos + 1] + 'INNER' + optimized[join_pos + 1:]
            sql_lower = optimized.lower()

        pos = join_pos + 1

    sql_lower = optimized.lower()
    pos = 0
    while True:
        not_pos = sql_lower.find('not not', pos)
        if not_pos == -1:
            break
        
        optimized = optimized[:not_pos] + optimized[not_pos + 7:]
        sql_lower = optimized.lower()

        pos = not_pos + 1

    while '  ' in optimized:
        optimized = optimized.replace('  ', ' ')

    optimized = optimized.replace(' ,', ',')
    optimized = optimized.replace('( ', '(')
    optimized = optimized.replace(' )', ')')
    sql_lower = optimized.lower()

    if ' join ' in sql_lower and ' on ' not in sql_lower:
        where_pos = sql_lower.find(' where ')
        if where_pos > 0:
            where_text = optimized[where_pos + 7:]
            where_end = len(where_text)
            
            for keyword in [' group by ', ' order by ', ' limit ', ' having ']:
                kw_pos = where_text.lower().find(keyword)

                if kw_pos >= 0 and kw_pos < where_end:
                    where_end = kw_pos

            conditions_text = where_text[:where_end]
            conditions = [c.strip() for c in conditions_text.split(' and ') if c.strip()]

            for condition in conditions:
                if '.' in condition:
                    join_pos = sql_lower.find(' join ')

                    if join_pos >= 0:
                        join_end = where_pos
                        before_where = optimized[:where_pos]
                        after_where = optimized[where_pos:]
                        last_join_pos = before_where.lower().rfind(' join ')

                        if last_join_pos >= 0:
                            optimized = before_where[:last_join_pos + 6] + f'ON {condition} ' + before_where[last_join_pos + 6:] + after_where
                            optimized = optimized.replace(f' {condition}', '', 1)
                    break

    return optimized


def check_query(sql):
    #print(f"\nЗапрос:\n{sql}")
    
    problems = analyze_query(sql)
    
    if problems:
        #print(f"\nНайдено проблем: {len(problems)}")
        for i, problem in enumerate(problems, 1):
            #print(f"{i}. {problem}")
            pass
        
        optimized = optimize_sql(sql)
        if optimized != sql:
            #print(f"\nОптимизированная версия:")
            #print(optimized)
            return optimized
    else:
        pass
        #print("\nПроблем не найдено!")
    return sql


def check_speed(query, cursor, name):
    start = time.time()
    cursor.execute(query)
    results = cursor.fetchall()
    end = time.time()

    print(name)
    print(str(round((end-start) * 100000)/100)+" Миллисекунд")
    print()


querys = [
# Пример 1: Плохой запрос
"""
SELECT * 
FROM users 
WHERE UPPER(gender) = 'Male' 
OR age = 30
ORDER BY UPPER(country)
""",
# Пример 2: Запрос с LIKE
"SELECT user_id, country FROM users WHERE country LIKE '%a%' OR gender LIKE '%m%'",
# Пример 3: Запрос без LIMIT
"SELECT user_id, country, income_level FROM users WHERE age >= 18 ORDER BY user_id DESC",
# Пример 4: Хороший запрос
"""
SELECT user_id, age, gender 
FROM users 
WHERE account_creation_year >= '2023' 
  AND account_creation_year < '2025'
  AND uses_premium_features = 'No'
ORDER BY account_creation_year DESC
LIMIT 100
"""
]

# Пример 5: Сложный запрос
complex_query = """
SELECT DISTINCT 
    user_id,
    country,
    (SELECT COUNT(*) FROM users u2 WHERE u2.country = u1.country) as country_user_count
FROM users u1
WHERE income_level IN ('High', 'Middle', 'Low')
"""

ai_optimized_complex_query = "SELECT u1.user_id, u1.country, country_counts.country_user_count FROM users u1 JOIN (SELECT country, COUNT(*) as country_user_count FROM users WHERE income_level IN ('High', 'Middle', 'Low') GROUP BY country) country_counts ON u1.country = country_counts.country WHERE u1.income_level IN ('High', 'Middle', 'Low')"

ai_optimized_querys = [
"SELECT gender, age, country FROM users WHERE UPPER(gender) = 'Male' OR age = 30 ORDER BY UPPER(country)",
"SELECT user_id, country FROM users WHERE country LIKE 'a%' OR gender LIKE 'm%'",
"SELECT user_id, country, income_level FROM users WHERE age >= 18 ORDER BY user_id DESC",
"SELECT user_id, age, gender FROM users WHERE account_creation_year BETWEEN '2023' AND '2024' AND uses_premium_features = 'No' ORDER BY account_creation_year DESC LIMIT 100"
]

optimized_querys = []

for query in querys:
    optimized_querys.append(check_query(query))

connect = sqlite3.connect('databases/instagram_users.db')
cursor = connect.cursor()

for i in range(len(optimized_querys)):
    check_speed(querys[i], cursor, "original:")
    check_speed(optimized_querys[i], cursor, "optimized:")
    check_speed(ai_optimized_querys[i], cursor, "AI optimized:")
    print()

check_speed(ai_optimized_complex_query, cursor, "AI complex:")

cursor.close()
connect.close()